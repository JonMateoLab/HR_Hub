"""Consulta runner: calls the T4 agent (app.agents.consulta.answer) and maps AskResult to what /api/ask persists.

- CLI missing / timeout / error / MCP failure  -> ConsultaUnavailable("Consulta no disponible: <motivo>") -> 503.
- Unverified answer (a figure no tool returned, unknown component id, table with figures) -> the text is NOT
  exposed: the persisted/returned answer is a fixed notice with verified=False and no components (TDS §7, §12;
  06-EVALUATION §5). The reasons stay in `meta` and in data/logs/consulta.jsonl.

One version (ADR-0041, amended 2026-11-03): v4, ONE merged engine on the v3 core, answers every question through
`run_v4`. There is no version switch, no per-request engine override and no shadow run. `_run_v1_v2` and the v2
package stay importable as donor / reference code (later commits port from it) and for the eval gate's `v2` engine;
the product never calls them. An engine fault that escapes `answer_v3` is a 503 with a generic message (the detail
is in the log).

TRACE: REQ FR-11, FR-13, FR-14 (TDS §7, §12); NFR-06; ADR-0038
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.agents.consulta import answer
from app.agents.consulta.session import LOG_PATH, turn_log_fields
from app.consulta.unverified import unverified_view

log = logging.getLogger(__name__)
UNAVAILABLE_MSG = "Consulta no disponible"
UNVERIFIED_MSG = (
    "No he podido verificar esta respuesta con el motor, así que no la muestro. "
    "Reformula la pregunta o consulta la vista correspondiente del portal."
)  # the figures of a rejected answer never leave the server; the UI shows `unverified.reason_text` instead


def consulta_version() -> str:
    """The one selectable version (ADR-0041)."""
    return "v4"


class ConsultaUnavailable(RuntimeError):
    pass


@dataclass
class ConsultaResult:
    answer_md: str
    charts: list[dict[str, Any]]
    tool_calls: list[dict[str, Any]]
    verified: bool
    components: list[dict[str, Any]] = field(default_factory=list)
    meta: dict[str, Any] = field(
        default_factory=dict
    )  # pipeline meta (LLM calls, per-stage times): latency tracking
    engine: str | None = None  # which version answered (v1 | v2 | v3); stored in turn.engine
    # v3-only extras lifted from AskResult.meta (see v3/pipeline.py); all None for v1/v2
    plan_json: dict[str, Any] | None = None
    state_json: dict[str, Any] | None = None
    plan_hash: str | None = None
    outcome: str | None = None
    trace_id: str | None = None
    understood: str | None = None
    assumptions: list[str] | None = None
    clarify_options: list[dict[str, str]] | None = None
    # v1/v2 non-verified turns: "clarify" («No he entendido…») | "unverified" (hidden). None when verified.
    unverified: dict[str, str] | None = (
        None  # {reason_code, reason_text}: closed category, no figure of the answer
    )


def redact_logs() -> bool:
    """The v3 trace's own switch (`SPP_CONSULTA_TRACE_REDACT`): when true no question text goes to a log we add."""
    from app.agents.consulta.v4.trace import default_redact

    return default_redact()


TURNS_LOG_NAME = "consulta-turns.jsonl"


def write_turn_link(
    res: Any, *, conversation_id: str, turn_seq: int, question: str, prev_question: str | None, engine: str,
    reset: bool = False, dropped: int = 0, path: Path | None = None,
) -> None:  # fmt: skip
    """One row per answered turn tying the engine's own log line (`trace_id` for v3, `question_id` for v2) to the
    conversation, the turn number and the previous question (a hash; the text only when not redacted). The v3 trace
    schema is closed, so this sidecar is what lets a production follow-up failure be rebuilt (design 20 WP-E)."""
    from app.agents.consulta.session import text_hash

    keep = not redact_logs()
    meta = getattr(res, "meta", None) or {}
    row = {
        "ts": datetime.now(UTC).isoformat(timespec="seconds"),
        "engine": engine,
        "conversation_id": conversation_id,
        "turn_seq": turn_seq,
        "trace_id": meta.get("trace_id"),
        "question_id": meta.get("question_id"),
        "outcome": getattr(res, "outcome", None),
        "question_hash": text_hash(question),
        "prev_question_hash": text_hash(prev_question),
        "reset": reset or None,
        "dropped": dropped or None,
    }
    if keep:
        row["question"] = question[:300]
        row["prev_question"] = prev_question[:300] if prev_question else None
    try:
        p = path or LOG_PATH.parent / TURNS_LOG_NAME
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a", encoding="utf-8") as f:
            f.write(json.dumps({k: v for k, v in row.items() if v is not None}, ensure_ascii=False) + "\n")
    except OSError:
        log.warning("consulta: could not write the turn link row", exc_info=True)


def _log_unverified(question: str, res: Any) -> None:
    try:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        row = {
            "ts": datetime.now(UTC).isoformat(timespec="seconds"),
            "question_id": res.meta.get("question_id"),
            "event": "unverified_hidden",
            "reasons": res.meta.get("reasons"),
            "question": question[:300],
            **turn_log_fields(),  # conversation_id, turn_seq, prev_question_hash
        }
        with LOG_PATH.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    except OSError:
        log.warning("consulta: could not write the unverified_hidden row to %s", LOG_PATH, exc_info=True)


def _run_v3(question: str, context: dict[str, Any], history: list[Any]) -> ConsultaResult:
    """v3 never hides an answer behind UNVERIFIED_MSG: a `failed` verdict already carries the honest fallback text
    and no components (design §12.3), so what v3 returns is what the user sees."""
    from app.agents.consulta.v4.pipeline import answer_v3

    try:
        res = answer_v3(question, context, history)
    except Exception as e:  # noqa: BLE001  a broken v3 is an honest 503, never a 500 or a made-up answer
        # `answer_v3` turns its own faults into a fallback answer; what reaches here escaped the engine itself.
        log.exception("consulta v3: error escaped the engine")
        raise ConsultaUnavailable(f"{UNAVAILABLE_MSG}: error interno") from e
    if res.error:
        raise ConsultaUnavailable(res.error)
    m = res.meta
    return ConsultaResult(
        answer_md=res.answer_md, charts=res.charts, tool_calls=res.tool_calls, verified=res.verified,
        components=res.components, meta=m, engine="v3", plan_json=m.get("plan_json"),
        state_json=m.get("state_json"), plan_hash=m.get("plan_hash"), outcome=m.get("outcome"),
        trace_id=m.get("trace_id"), understood=m.get("understood"), assumptions=m.get("assumptions"),
        clarify_options=m.get("clarify_options"),
    )  # fmt: skip


def run_consulta(question: str, context: dict[str, Any], history: list[Any]) -> ConsultaResult:
    """The product path: always the merged v4 engine."""
    return run_v4(question, context, history)


def _run_v1_v2(question: str, context: dict[str, Any], history: list[Any], engine: str) -> ConsultaResult:
    if engine == "v2":
        from app.agents.consulta.v2 import answer_v2

        res = answer_v2(question, context, history)
    else:
        res = answer(question, context, history)
    if res.error:
        raise ConsultaUnavailable(res.error)
    if not res.verified and res.meta.get(
        "non_answer"
    ):  # «No he entendido…»: shown as the clarification it is, never verified
        return ConsultaResult(
            res.answer_md, [], res.tool_calls, False, [], res.meta, engine, outcome="clarify"
        )
    if not res.verified:
        _log_unverified(question, res)
        return ConsultaResult(
            UNVERIFIED_MSG, [], res.tool_calls, False, [], res.meta, engine, outcome="unverified",
            unverified=unverified_view(res.meta.get("reasons")),
        )  # fmt: skip
    return ConsultaResult(res.answer_md, res.charts, res.tool_calls, True, res.components, res.meta, engine)


# ---------------------------------------------------------------------------------------------- v4
# v4 (ADR-0041, amended 2026-11-03): ONE merged engine, never two engines side by side. It runs on the v3 core (typed
# QPL plan, deterministic compiler, per-turn state of what the user SAW, VC verifier, templates) and v2 is no longer
# called. What v2 did better (follow-ups: list ops, pronouns, sibling / metric swaps, clarify on missing referents;
# the "vs plan" context) is ported INTO this core trait by trait, each measured by the gate, and the v2 code that a
# port replaces is deleted. One engine = one context, half the LLM calls, no engine switch mid-conversation.
V4_ENGINE = "merged"  # meta["v4"]["engine"]: what answered (there is no other engine to fall back to)


def run_v4(question: str, context: dict[str, Any], history: list[Any]) -> ConsultaResult:
    res = _run_v3(question, context, history)
    meta = dict(res.meta or {})
    meta["v4"] = {"engine": V4_ENGINE, "core": "v3"}
    return replace(res, meta=meta)
