"""Per-question trace of Consulta (design 18 §11.1): one JSON line per question, the data behind every panel and the gate.

Why version-agnostic: the gate (evals/consulta/gate) and `consulta_report.py` read traces, not engine internals, so the
v2-vs-v3 comparison is made on the same record. v3 fills every field; v2 can emit the same shape with
`trace_from_v2_meta` (stages are named by the engine, `t` is an open dict, absent fields keep their defaults).

Privacy (09 §7): a trace carries HASHES of the question, the delexicalised form, the plan and the answer. The text
itself (`question_text`, `answer_text`, `plan`) is optional, for local debugging (`?debug=1`, admin only) and is dropped
by `TraceWriter(redact=True)`, the mode used when the line leaves the laptop (App Insights / Log Analytics).

TRACE: design 18 §10.5, §11.1, §11.2; ADR-0038
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.paths import DATA_DIR

log = logging.getLogger(__name__)
REDACT_ENV = "SPP_CONSULTA_TRACE_REDACT"

TRACE_SCHEMA = "1"
DEFAULT_TRACE_PATH = DATA_DIR / "logs" / "consulta-v3.jsonl"

# Stage keys of `Trace.t` (ms). v3 uses all of them (the §10.5 latency budget is per stage); v2 reports its own stage
# names (planner, requester, ...) in the same dict, so readers must treat the keys as open.
STAGES_V3 = ("resolve", "cache", "llm", "repair", "exec", "answer", "verify", "wording", "total")
# v2 stage -> nearest v3 stage, for cross-version latency tables
V2_STAGE_MAP = {
    "planner": "llm",
    "requester": "exec",
    "analyzer": "exec",
    "visualizer": "answer",
    "writer": "wording",
    "verifier": "verify",
}

# `verdict.outcome` values (§8.3); the gate counts `failed` as a false rejection
OUTCOMES = (
    "verified",
    "verified_with_assumption",
    "clarify",
    "honest_no",
    "refused",
    "failed",
    "unavailable",
)


def hash_text(text: str | None, n: int = 16) -> str | None:
    """Short sha256 of a text (None stays None): what a trace stores instead of the text."""
    if text is None:
        return None
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:n]


def hash_obj(obj: Any, n: int = 16) -> str:
    """Hash of a JSON-able object in canonical form (sorted keys): the v2 stand-in for a canonical `plan_hash`."""
    blob = json.dumps(obj, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:n]


class LlmCall(BaseModel):
    """One LLM call: role (translate|repair|retry|wording; v2: planner|writer), model, tokens, cost."""

    model_config = ConfigDict(extra="forbid")

    role: str
    model: str | None = None  # what we asked for (config)
    resolved_model: str | None = None  # the full id the CLI reports it ran (`modelUsage` key); None = not reported
    ms: int = 0
    in_tok: int | None = None
    out_tok: int | None = None
    cost_usd: float | None = None
    ok: bool = True


class StepTrace(BaseModel):
    """One executed plan step: how many engine requests it made, rows returned, time, and the request hashes."""

    model_config = ConfigDict(extra="forbid")

    id: str
    requests: int = 0
    rows: int = 0
    ms: int = 0
    request_hashes: list[str] = Field(default_factory=list)


class MentionStats(BaseModel):
    model_config = ConfigDict(extra="forbid")

    n: int = 0
    near: int = 0
    unknown: int = 0
    ambiguous: int = 0


class VerdictTrace(BaseModel):
    """Verifier outcome (§8.3): `checks` maps VC-xx -> pass|fail|annotated; `bug` marks an execution/template fault."""

    model_config = ConfigDict(extra="forbid")

    outcome: str | None = None
    checks: dict[str, str] = Field(default_factory=dict)
    retry: bool = False
    bug: bool = False


class Trace(BaseModel):
    """The §11.1 record. Every field has a default so any engine version can emit a partial trace."""

    model_config = ConfigDict(extra="forbid")

    schema_version: str = TRACE_SCHEMA
    trace_id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    ts: str = Field(default_factory=lambda: datetime.now(UTC).isoformat(timespec="seconds"))
    engine: str = "v3"  # v1 | v2 | v3
    versions: dict[str, str] = Field(
        default_factory=dict
    )  # qpl, catalog, lexicon, translator, templates, engine
    user_hash: str | None = None
    conversation_id: str | None = None
    turn_seq: int | None = None
    load_id: str | None = None
    question_hash: str | None = None
    prev_question_hash: str | None = None  # optional: no caller fills it yet (the state keeps no text)
    delex_hash: str | None = None
    state_digest: str | None = None
    path: str | None = None  # recognizer | cache_t0 | cache_t1 | llm
    cache: dict[str, str] = Field(default_factory=dict)  # level -> hit | miss | skip (t0, t1, answer)
    llm_calls: list[LlmCall] = Field(default_factory=list)
    mentions: MentionStats = Field(default_factory=MentionStats)
    plan_hash: str | None = None
    plan_outputs: list[str] = Field(default_factory=list)
    qv_errors: list[str] = Field(default_factory=list)
    ranges_unavailable: list[str] = Field(
        default_factory=list
    )  # VC-11 siblings that could not be computed (measure|level)
    errors: list[str] = Field(
        default_factory=list
    )  # `where: Type: short message` of every caught fault that changed the outcome
    dropped_components: list[str] = Field(default_factory=list)  # component ids the renderer could not draw (named, not vanished)
    state_reset: bool = (
        False  # the incoming conversation state was corrupt or of another version and was dropped
    )
    steps: list[StepTrace] = Field(default_factory=list)
    verdict: VerdictTrace = Field(default_factory=VerdictTrace)
    answer_hash: str | None = None
    t: dict[str, float] = Field(default_factory=dict)  # ms per stage, plus `total`
    # local debug only (dropped when redacted): what the engine understood, shown beside the answer with ?debug=1
    plan: dict[str, Any] | None = None
    question_text: str | None = None
    answer_text: str | None = None

    # --- derived ---------------------------------------------------------------------------------------------
    @property
    def cost_usd(self) -> float:
        return round(sum(c.cost_usd or 0.0 for c in self.llm_calls), 6)

    @property
    def resolved_models(self) -> list[str]:
        return [c.resolved_model for c in self.llm_calls if c.resolved_model]

    @property
    def n_llm_calls(self) -> int:
        return len(self.llm_calls)

    @property
    def total_ms(self) -> float | None:
        return self.t.get("total")

    def cache_hit(self) -> bool:
        return self.path in ("cache_t0", "cache_t1") or any(v == "hit" for v in self.cache.values())

    # --- serialisation ---------------------------------------------------------------------------------------
    def to_dict(self, redact: bool = False) -> dict[str, Any]:
        d = self.model_dump(mode="json")
        if redact:
            for k in ("plan", "question_text", "answer_text"):
                d.pop(k, None)
        return d

    def to_line(self, redact: bool = False) -> str:
        return json.dumps(self.to_dict(redact), ensure_ascii=False, sort_keys=True)


def default_redact() -> bool:
    """`SPP_CONSULTA_TRACE_REDACT` (1/0) wins; without it the text is dropped whenever the app runs behind easy-auth
    (the line may leave the laptop: Log Analytics), and kept for local debugging otherwise."""
    raw = os.environ.get(REDACT_ENV)
    if raw is not None and raw.strip():
        return raw.strip().lower() not in ("0", "false", "no", "off")
    return os.environ.get("SPP_AUTH_MODE", "").strip().lower() == "easy-auth"


class TraceWriter:
    """Appends one JSON line per trace (thread-safe, flushed per line so a crash loses nothing)."""

    def __init__(self, path: Path | str | None = None, redact: bool | None = None):
        self.path = Path(path) if path else DEFAULT_TRACE_PATH
        self.redact = default_redact() if redact is None else redact
        self._lock = threading.Lock()

    def write(self, trace: Trace) -> None:
        """Never raises (observability must not break an answer), but never silent: a failure is logged with the trace id."""
        try:
            line = trace.to_line(self.redact)
            with self._lock:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with self.path.open("a", encoding="utf-8") as f:
                    f.write(line + "\n")
        except Exception:  # noqa: BLE001 - OSError, or a value `to_line` cannot serialise
            log.warning("consulta v3: trace %s not written to %s", trace.trace_id, self.path, exc_info=True)


def read_traces(path: Path | str) -> Iterator[Trace]:
    """Reads a trace file back (skips blank / corrupt lines: a half-written last line is normal after a crash)."""
    p = Path(path)
    if not p.exists():
        return
    for line in p.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            yield Trace.model_validate_json(line)
        except ValueError:
            continue


class TraceBuilder:
    """Accumulates a trace while the pipeline runs: `with tb.stage("exec"): ...`, `tb.llm_call(...)`, `tb.build()`.

    Stage time is accumulated (a repair re-enters a stage), `total` is wall time from construction to `build()`.
    """

    def __init__(self, engine: str = "v3", **fields: Any):
        self._t0 = time.monotonic()
        self._t: dict[str, float] = {}
        self.trace = Trace(engine=engine, **fields)

    @contextmanager
    def stage(self, name: str) -> Iterator[None]:
        t = time.monotonic()
        try:
            yield
        finally:
            self._t[name] = self._t.get(name, 0.0) + (time.monotonic() - t) * 1000

    def llm_call(self, role: str, model: str | None = None, ms: int = 0, **kw: Any) -> LlmCall:
        c = LlmCall(role=role, model=model, ms=int(ms), **kw)
        self.trace.llm_calls.append(c)
        return c

    def step(
        self, id: str, requests: int = 0, rows: int = 0, ms: int = 0, request_hashes: list[str] | None = None
    ) -> None:
        self.trace.steps.append(
            StepTrace(id=id, requests=requests, rows=rows, ms=int(ms), request_hashes=request_hashes or [])
        )

    def set_question(self, question: str, keep_text: bool = False) -> None:
        self.trace.question_hash = hash_text(question)
        if keep_text:
            self.trace.question_text = question

    def set_answer(self, answer_md: str | None, components: Any = None, keep_text: bool = False) -> None:
        """`answer_hash` covers answer_md + components (DT-1: the byte-for-byte identity of an answer)."""
        blob = (answer_md or "") + json.dumps(
            components or [], sort_keys=True, ensure_ascii=False, default=str
        )
        self.trace.answer_hash = hash_text(blob)
        if keep_text:
            self.trace.answer_text = answer_md

    def build(self) -> Trace:
        self.trace.t = {k: round(v, 1) for k, v in self._t.items()}
        self.trace.t["total"] = round((time.monotonic() - self._t0) * 1000, 1)
        return self.trace


def trace_from_v2_meta(
    meta: dict[str, Any],
    question: str,
    answer_md: str | None = None,
    verified: bool | None = None,
    plan: dict[str, Any] | None = None,
    model: str | None = None,
    components: Any = None,
    keep_text: bool = False,
) -> Trace:
    """Builds the same record from a v2 `AskResult.meta` (llm_calls, llm_by_stage, llm_ms, stage_ms, cost_usd, latency_s).

    v2 has no per-call tokens and no per-call cost: the total cost is attached to the first call so `Trace.cost_usd`
    stays right. `plan_hash` is the hash of the canonical v2 plan, so the gate can compare plans across runs.
    """
    tb = TraceBuilder("v2")
    tb.set_question(question, keep_text)
    tb.set_answer(answer_md, components, keep_text)
    by_stage: dict[str, int] = meta.get("llm_by_stage") or {}
    llm_ms: dict[str, int] = meta.get("llm_ms") or {}
    first = True
    for stage, n in by_stage.items():
        for i in range(int(n)):
            tb.llm_call(
                stage,
                model=model if stage == "planner" else None,
                ms=int(llm_ms.get(stage, 0)) // max(int(n), 1),
                cost_usd=meta.get("cost_usd") if first and i == 0 else None,
            )
        first = False
    p = plan if plan is not None else meta.get("plan")
    if isinstance(p, dict):
        tb.trace.plan_hash = hash_obj(p)
        if keep_text:
            tb.trace.plan = p
    tb.trace.verdict = VerdictTrace(
        outcome=("verified" if verified else ("clarify" if meta.get("non_answer") else "failed"))
        if verified is not None
        else None,
        retry=bool(meta.get("planner_timeouts") or meta.get("writer_repaired")),
    )
    tb.trace.t = {k: float(v) for k, v in (meta.get("stage_ms") or {}).items()}
    if meta.get("latency_s") is not None:
        tb.trace.t["total"] = round(float(meta["latency_s"]) * 1000, 1)
    tb.trace.path = "llm" if by_stage.get("planner") else "recognizer"
    return tb.trace
