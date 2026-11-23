"""Consulta v2 orchestration (ADR-0025): Planner -> Data Requester -> Analyzer -> Visualizer -> Writer -> Verifier.

Code-orchestrated, each step a typed contract, each step logged to data/logs/consulta.jsonl with
(step, inputs hash, outputs hash, ms). Two LLM calls at most per question (+1 repair each): the Planner (JSON, no
tools) and the Writer (text, no tools). Everything between them is deterministic, so the LLM never computes a
figure and never chooses a chart.

`answer_v2` has the signature and result type of v1 `answer`; failures to reach the CLI come back as
`AskResult(error="Consulta no disponible: ...")`, an answer whose figures / components / tables fail verification
as `verified=False` (the API hides it).

TRACE: REQ FR-11, FR-13, FR-14 (TDS §7, §12); NFR-06, NFR-07; ADR-0006, ADR-0007, ADR-0025
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import uuid
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.agents.consulta import verify as V
from app.agents.consulta.agent import UNAVAILABLE, AskResult
from app.agents.consulta.semantic import fold, load_semantic_layer
from app.agents.consulta.session import LOG_PATH, digest, turn_log_fields
from app.agents.consulta.v2 import guards as G
from app.agents.consulta.v2 import llm as L
from app.agents.consulta.v2 import rules as R
from app.agents.consulta.v2 import semcheck as SC
from app.agents.consulta.v2.ambiguity import ambiguity_note
from app.agents.consulta.v2.components import ToolsComponentFactory
from app.agents.consulta.v2.convops import (
    effective_history,
    referent_clarification,
    repair_inverted_exclusion,
    resolve_backlog_period,
)
from app.agents.consulta.v2.deterministic import (
    BACKLOG_MARGIN_MESSAGE,
    agenda_answer,
    alert_pair_answer,
    backlog_vs_plan_answer,
    bw_variants_answer,
    compound_message,
    condition_answer,
    engine_text,
    euros_answer,
    missing_cci_answer,
    no_bd_plan_answer,
    owners_answer,
    reconciliation_answer,
    refusal_message,
)
from app.agents.consulta.v2.followup import (
    BARE_FOLLOW_UP,
    is_bare_follow_up,
    resolve_direct,
    resolve_follow_up,
)
from app.agents.consulta.v2.glossary import glossary_answer
from app.agents.consulta.v2.guards import CLARIFY, is_vague_request
from app.agents.consulta.v2.missing_rev import missing_tracking_answer
from app.agents.consulta.v2.perimeter import (
    complex_question_message,
    perimeter_footer,
    stamp_subtitles,
)
from app.agents.consulta.v2.planner import plan_question
from app.agents.consulta.v2.thresholds import threshold_answer
from app.agents.consulta.v2.writer import ensure_components_placed, writer_system_prompt, writer_user_prompt
from app.analysis.analyzer import analyze
from app.analysis.contracts import DATA_INTENTS, Component, ComponentChoice, Evidence, Finding, Plan
from app.analysis.data_access import DataAccess, DataError
from app.analysis.requester import gather
from app.analysis.visual_policy import visualize

PROMPT_VERSION = "v2"
DEFAULT_MODEL = "sonnet"
DEFAULT_PLANNER_MODEL = "haiku"
NO_UNDERSTAND = (
    "No he entendido la pregunta. Reformúlala indicando la métrica (p. ej. Revenue, Sales, CCI%) y el perímetro "
    "(p. ej. un Sub-CG o un cliente)."
)
OUT_OF_SCOPE = (
    "Solo puedo responder sobre las cifras del cierre PRD de Sep FY27 (extracto Book1 de MMS/MMB/MME): Sales, Revenue, CCI%, backlog, "
    "Missing Revenues, desviaciones vs plan y alertas."
)
# A listing (ranking, comparison, composition, detail) is the engine's sentence: every group, every figure a fact display.
# The writer only paraphrased it, and it was the one that truncated lists («El resto, 6 grupos…») or invented limitations
# («el paquete no trae…»); skipping it also saves the slowest LLM call of the answer (bank baseline 2026-10-28, latency).
# Narrative intents (valor, puente_desviacion, causas, acciones, alertas, definicion) keep the writer.
WRITERLESS_INTENTS = ("ranking_desviacion", "comparacion", "composicion", "detalle")
SPP_DATA_TAG = re.compile(r"</?spp_data>", re.I)
UNVERIFIED_PLAN = "No he podido interpretar el seguimiento con el contexto de la conversación; reformula la pregunta completa."
SIN_FUENTE_GENERIC = "Sin fuente: este extracto (Book1, de MMS/MMB/MME) no incluye ese dato."


class StepLog:
    """Audit trail: one JSON line per pipeline step (never raises; the audit log must not break an answer)."""

    def __init__(self, question_id: str, path: Path | None = None):
        self.qid = question_id
        self.path = path or LOG_PATH
        self.steps: list[dict[str, Any]] = []

    def step(self, name: str, inputs: Any, outputs: Any, ms: int, **extra: Any) -> None:
        row = {
            "ts": datetime.now(UTC).isoformat(timespec="seconds"),
            "question_id": self.qid,
            "version": PROMPT_VERSION,
            "step": name,
            "inputs_hash": digest(inputs, 16),
            "outputs_hash": digest(outputs, 16),
            "ms": ms,
            **turn_log_fields(),  # conversation_id, turn_seq, prev_question_hash (design 20 WP-E)
            **extra,
        }
        self.steps.append(row)
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
        except OSError:
            pass


def _ms(t0: float) -> int:
    return int((time.monotonic() - t0) * 1000)


_NOT_FOUND = re.compile(r"cliente\s+no\s+encontrado\s*:\s*(.+)", re.I)
_NO_ROWS = re.compile(
    r"Ninguna fila con Master Client Level 1 Name = '([^']+)'|Cliente no encontrado: '([^']+)'"
)


def client_not_found_text(name: str, data: DataAccess | None) -> str:
    """«No encuentro un cliente llamado X», with the closest client names of the close (difflib over simplified names):
    never the generic «sin fuente: este extracto no incluye ese dato», which says the DATA is missing, not the name."""
    import difflib

    from app.agents.consulta import catalog as C
    from app.agents.consulta.semantic import simplify_name

    clean = C.fence_label(name)
    close: list[str] = []
    values = getattr(data, "dimension_values", None)
    if values is not None:
        try:
            names = list(values("Master Client Level 1 Name", 1000))
        except Exception:  # noqa: BLE001  (suggestions are a courtesy: never break the honest answer)
            names = []
        by_simple = {simplify_name(n): n for n in names}
        close = [
            by_simple[k]
            for k in difflib.get_close_matches(simplify_name(name), list(by_simple), n=3, cutoff=0.6)
        ]
    text = f"No encuentro un cliente llamado «{clean}» en el cierre."
    if close:
        text += " ¿Te refieres a " + " o ".join(f"«{c}»" for c in close) + "?"
    return text + " Dime el nombre tal como aparece en Book1 o un alias habitual."


def sin_fuente_text(plan: Plan, data: DataAccess | None = None) -> str:
    """Deterministic «sin fuente» wording from the semantic layer (no figures, nothing for the LLM to invent)."""
    m = _NOT_FOUND.match(plan.topic or "")
    if m:
        return client_not_found_text(m.group(1).strip(), data)
    layer = load_semantic_layer()
    topic = fold(plan.topic or "")
    for n in layer.no_source:
        if topic and (fold(n.topic) == topic or topic in {fold(s) for s in n.synonyms}):
            return n.answer
    if plan.period or topic in ("", "otros periodos"):
        return layer.time["other_period_answer"]
    return SIN_FUENTE_GENERIC


def _verify(
    answer_md: str,
    plan: Plan,
    evidence: Evidence,
    findings: list[Finding],
    comps: list[Component],
    question: str,
) -> V.Verification:
    calls = [
        {
            "tool": "evidence",
            "args": plan.model_dump(),
            "result": {
                "facts": [f.model_dump() for f in evidence.facts],
                "findings": [f.model_dump(exclude={"data"}) for f in findings],
            },
        }
    ]
    return V.verify(answer_md, calls, {c["id"]: c for c in comps}, question)


def _result(
    answer_md: str,
    comps: list[Component],
    plan: Plan | None,
    log: StepLog,
    meta: dict[str, Any],
    verified: bool,
    reasons: list[str],
) -> AskResult:
    meta["reasons"] = reasons
    meta["steps"] = [{"step": s["step"], "ms": s["ms"]} for s in log.steps]
    # latency tracking (bank baseline 2026-10-28): wall time per stage (a repaired writer counts twice), the LLM stages
    # that were skipped because the answer was deterministic, and where the seconds went (CLI wait vs engine)
    stage_ms: dict[str, int] = {}
    for st in log.steps:
        stage_ms[st["step"]] = stage_ms.get(st["step"], 0) + int(st["ms"])
    meta["stage_ms"] = stage_ms
    meta["skipped_llm"] = [st for st in ("planner", "writer") if not meta["llm_by_stage"].get(st)]
    meta["plan"] = plan.model_dump() if plan else None
    # the plan rides on the planner entry (persisted with the turn): follow-ups start from it. No extra entry, so
    # the «N consultas al motor» count shown by the portal does not change.
    tool_calls = [
        {"tool": f"v2.{s['step']}", "args": {"ms": s["ms"], **({"plan": meta["plan"]} if s["step"] == "planner" and meta["plan"] else {})}}
        for s in log.steps
    ]  # fmt: skip
    return AskResult(
        answer_md=answer_md,
        charts=[c for c in comps if c.get("type") == "chart"],
        components=comps,
        tool_calls=tool_calls,
        verified=verified and bool(answer_md),
        meta=meta,
    )


def answer_v2(
    question: str,
    context: dict[str, Any] | None = None,
    history: Sequence[Any] | None = None,
    *,
    run: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    claude_bin: str | None = None,
    timeout: int = L.TOTAL_TIMEOUT_S,
    model: str | None = None,
    work_dir: Path | None = None,
    data: DataAccess | None = None,
    log_path: Path | None = None,
) -> AskResult:
    qid = uuid.uuid4().hex[:12]
    meta: dict[str, Any] = {
        "question_id": qid,
        "prompt_version": PROMPT_VERSION,
        "llm_calls": 0,
        "llm_by_stage": {},  # LLM calls per stage (planner / writer), timeouts and repairs included
        "llm_ms": {},  # milliseconds spent waiting for the CLI per stage
        "requests": 0,
    }
    bin_ = claude_bin or os.environ.get("SPP_CLAUDE_BIN") or shutil.which("claude")
    if not bin_:
        return AskResult(
            error=f"{UNAVAILABLE}el CLI `claude` no está instalado o no está en el PATH", meta=meta
        )
    # planner on Haiku: same golden score as Sonnet, no 20 s timeouts (evals 2026-10-26)
    planner_model = model or os.environ.get("SPP_CONSULTA_PLANNER_MODEL", DEFAULT_PLANNER_MODEL)
    t_start = time.monotonic()
    log = StepLog(qid, log_path)
    tmp = Path(tempfile.mkdtemp(prefix="spp-consulta2-", dir=work_dir))
    cost = [0.0]

    def remaining() -> float:
        return timeout - (time.monotonic() - t_start)

    def llm(
        system: str, mdlname: str, budget: str, cap: float, stage: str = "llm"
    ) -> Callable[[str, float], tuple[str, float | None]]:
        def go(user: str, to: float) -> tuple[str, float | None]:
            t_call = time.monotonic()
            try:
                r = L.call_llm(
                    bin_,
                    system,
                    user,
                    model=mdlname,
                    budget_usd=budget,
                    timeout=min(to, cap, remaining()),
                    cwd=tmp,
                    run=run,
                )
            finally:  # a timed-out call also costs its seconds: latency tracking counts it
                meta["llm_by_stage"][stage] = meta["llm_by_stage"].get(stage, 0) + 1
                meta["llm_ms"][stage] = meta["llm_ms"].get(stage, 0) + _ms(t_call)
            meta["llm_calls"] += 1
            cost[0] += r.cost_usd or 0.0
            return r.text, r.cost_usd

        return go

    try:
        if data is None:
            from app.agents.consulta.v2.adapter import default_data_access

            data = default_data_access()
        history = effective_history(history)  # a turn without a plan (no entendí, clarification) is not the context
        question_asked = question  # the user's own words: the period guard of the verifier reads them
        question = R.drop_current_period_words(
            R.fold_typos(question)
        )  # «cleintes» -> clientes; «este mes» = the loaded close
        if (
            g_md := glossary_answer(question)
        ) is not None:  # «¿Qué son las pequeñas cuentas, Sub-CG 0?»: no LLM
            return _finish(g_md, [], None, log, meta, cost, t_start, True, [])
        if (
            th_md := threshold_answer(question)
        ) is not None:  # «¿con qué umbral salta la alerta de…?»: the rule book, no LLM
            return _finish(th_md, [], None, log, meta, cost, t_start, True, [])
        if G.is_ambiguous_small_clients(
            question
        ):  # «los clientes pequeños, ¿cuánto suman?»: three readings, ask (no figures)
            return _finish(G.SMALL_CLIENTS_CLARIFY, [], None, log, meta, cost, t_start, True, [])
        if not history and is_bare_follow_up(
            question
        ):  # «¿Y el año pasado?» with nothing before: ask what, no figures
            return _finish(BARE_FOLLOW_UP, [], None, log, meta, cost, t_start, True, [])
        if history and (clar := referent_clarification(question, history)) is not None:
            return _finish(clar, [], None, log, meta, cost, t_start, True, [])  # «el otro», «sin ellos»: no referent, ask
        if is_vague_request(question):  # «Dame los datos»: ask what, with examples (no LLM, no figures)
            return _finish(CLARIFY, [], None, log, meta, cost, t_start, True, [])
        if (
            refusal := refusal_message(question)
        ) is not None:  # role-play, «tu mejor suposición», k$ + k€: fixed refusals
            return _finish(refusal, [], None, log, meta, cost, t_start, True, [])
        if G.is_bare_ranking(
            question, bool(history)
        ):  # «el mejor cliente», «dime el top»: which metric? (no LLM, no figures)
            return _finish(G.RANKING_CLARIFY, [], None, log, meta, cost, t_start, True, [])
        if (
            md_mr := missing_tracking_answer(question, history, data)
        ) is not None:  # «¿es recuperable?», «¿en qué contrato?»
            return _finish(md_mr, [], None, log, meta, cost, t_start, True, [])
        if R.asks_backlog_margin(
            question
        ):  # «CCI% del backlog»: no such metric (K-056); no planner, no figures
            return _finish(BACKLOG_MARGIN_MESSAGE, [], None, log, meta, cost, t_start, True, [])
        if R.is_compound_condition(
            question
        ):  # AND / OR of conditions = v3 (ADR-0038): say so, no planner call
            msgs = [c.metric for c in R.conditions(question)]
            return _finish(compound_message(msgs), [], None, log, meta, cost, t_start, True, [])
        # ---- 1. Planner
        from app.agents.consulta.v2.planner import planner_system_prompt

        t0 = time.monotonic()
        recovered: dict[str, Plan | None] = {}
        planner_llm = _with_timeout_retry(
            llm(planner_system_prompt(data), planner_model, L.PLANNER_BUDGET_USD, L.PLANNER_TIMEOUT_S, "planner"),
            log, meta, remaining,
        )  # fmt: skip
        try:
            plan, trace = None, {"calls": 0, "cost": 0.0, "repaired": False, "error": None, "follow_up": None}

            def recover(q: str, hist: Sequence[Any]) -> Plan | None:
                got = plan_question(q, context, hist, data, planner_llm, L.PLANNER_TIMEOUT_S)[0]  # type: ignore[arg-type]
                recovered["prev"] = (
                    got  # the previous turn's plan: provenance of the follow-up's filters (verifier i)
                )
                return got

            plan = resolve_backlog_period(question_asked, history, data)  # «año fiscal en curso» is dropped from `question`
            plan = plan or resolve_direct(question, context, data, history)
            if plan is not None:
                trace["follow_up"] = "direct"
            else:
                plan = resolve_follow_up(question, history, data, recover)
            if plan is not None and trace["follow_up"] is None:
                trace["follow_up"] = "deterministic"
            if plan is None:
                plan, trace = plan_question(
                    question, context, history, data, planner_llm, L.PLANNER_TIMEOUT_S
                )
        except L.LlmTimeout as e:
            log.step("planner", {"q": question}, None, _ms(t0), error=f"timeout: {e}")
            return _finish(complex_question_message(question), [], None, log, meta, cost, t_start, True, [])
        log.step(
            "planner",
            {"q": question, "history": len(history or [])},
            plan.model_dump() if plan else None,
            _ms(t0),
            llm_calls=trace["calls"],
            repaired=trace["repaired"],
            error=trace["error"],
        )
        meta["planner"] = trace
        if plan is None:
            nf = _NO_ROWS.search(trace.get("error") or "")
            if (
                nf
            ):  # the planner kept asking for a client that is not in the close: say so, with the close names
                return _finish(
                    client_not_found_text(nf.group(1) or nf.group(2), data),
                    [],
                    None,
                    log,
                    meta,
                    cost,
                    t_start,
                    True,
                    [],
                )
            meta["non_answer"] = True  # «No he entendido» is a clarification request, never a verified answer
            return _finish(
                NO_UNDERSTAND, [], None, log, meta, cost, t_start, False, ["no entendí la pregunta"]
            )
        plan = repair_inverted_exclusion(question_asked, plan, data)
        if plan.intent in ("sin_fuente", "fuera_de_alcance"):
            md = sin_fuente_text(plan, data) if plan.intent == "sin_fuente" else OUT_OF_SCOPE
            route = [
                *SC.plan_reasons(question_asked, plan, bool(history)),
                *SC.sin_fuente_client_reasons(plan, data),
            ]  # g18 (d): never refuse what has an answer
            return _finish(md, [], plan, log, meta, cost, t_start, not route, route)
        if plan.intent in DATA_INTENTS and (early := SC.followup_reasons(question, plan, history)):
            # the plan lost the conversation (metric / dimension): no engine query and no writer call can fix it
            return _finish(UNVERIFIED_PLAN, [], plan, log, meta, cost, t_start, False, early)
        # ---- 2. Data Requester
        t0 = time.monotonic()
        g = gather(plan, data)
        meta["requests"] = g.requests
        log.step(
            "requester",
            plan.model_dump(),
            {k: r.request_hash for k, r in g.results.items()},
            _ms(t0),
            requests=g.requests,
        )
        # ---- 3. Analyzer
        t0 = time.monotonic()
        findings = analyze(g)
        evidence = g.book.evidence()
        log.step(
            "analyzer",
            {k: r.request_hash for k, r in g.results.items()},
            [f.model_dump() for f in findings],
            _ms(t0),
            facts=len(evidence.facts),
        )
        # ---- 4. Visualizer
        t0 = time.monotonic()
        factory = ToolsComponentFactory(data.tools, g)  # type: ignore[attr-defined]
        comps, choices = visualize(plan, evidence, findings, factory)
        if (
            G.asks_for_chart(question)
            and plan.intent in ("comparacion", "ranking_desviacion", "detalle")
            and not any(c.get("type") == "chart" for c in comps)
        ):
            chart = factory.requested_chart(findings)
            if chart is not None:
                comps = [chart, *comps][:2]
                choices = [
                    ComponentChoice(
                        id=chart["id"],
                        type="chart",
                        kind="bar",
                        title=str(chart.get("title") or ""),
                        rule="requested-chart",
                        reason="El usuario pidió un gráfico: barras de los grupos que lista el motor (la tabla, si la hay, queda como detalle).",
                    ),
                    *choices,
                ][:2]
        log.step(
            "visualizer",
            [f.id for f in findings],
            [c["id"] for c in comps],
            _ms(t0),
            rules=[c.rule for c in choices],
        )
        meta["components"] = [c.model_dump() for c in choices]
        stamp_subtitles(comps, plan, data.period_label)
        # ---- 5. Writer (+ one repair on a verification failure) / 6. Verifier
        return _write_and_verify(
            question,
            plan,
            evidence,
            findings,
            comps,
            choices,
            llm,
            log,
            meta,
            cost,
            t_start,
            remaining,
            footer=_ambiguity(plan, question, data)
            + _year_note(question_asked, plan)
            + _scope_note(question_asked, plan, history)
            + _small_accounts_note(plan, question)
            + _assumption_note(plan, question, history)
            + perimeter_footer(plan, data.period_label),
            data=data,
            history=history,
            prev_plan=recovered.get("prev"),
        )
    except L.LlmUnavailable as e:
        return AskResult(error=f"{UNAVAILABLE}{e}", meta=_final_meta(meta, cost, t_start))
    except DataError as e:
        return AskResult(error=f"{UNAVAILABLE}datos: {e}", meta=_final_meta(meta, cost, t_start))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


_SUPERLATIVE = re.compile(r"\b(?P<w>mejor|peor)(?:es)?\b", re.I)


def _assumption_note(plan: Plan, question: str, history: Sequence[Any] | None) -> str:
    """«¿Cuál es el peor Sub-CG?» names no metric: the engine ranks the deviation vs plan (the portfolio reading) and SAYS
    it assumed so, never silently (qset S265)."""
    if (
        history
        or plan.intent != "ranking_desviacion"
        or plan.condition is not None
        or not plan.metrics
        or not plan.group_by
    ):
        return ""
    if (
        R.question_families(question)
        or G.metrics_in_question(question)
        or not (sup := _SUPERLATIVE.search(question or ""))
    ):
        return ""
    if re.search(r"plan|desviaci|b/\(w\)|lfy|a[ñn]o\s+(?:pasado|anterior)", question or "", re.I):
        return ""
    base = (
        "Sales"
        if R.plan_families(plan.metrics) == {"sales"}
        else "CCI%"
        if R.plan_families(plan.metrics) == {"margin"}
        else "Revenue"
    )
    noun = {"Sub-CG": "Sub-CG", R.CLIENT_DIM: "cliente", "Cluster": "cluster"}.get(
        plan.group_by[0], plan.group_by[0]
    )
    word = "mejor" if sup.group("w").casefold() == "mejor" else "peor"
    return (
        f"\n\n*Asumo el criterio: el {word} {noun} en {base} frente al plan ({plan.metrics[0]}); "
        "dime si lo quieres por otra métrica (Revenue, Sales, CCI%...).*"
    )


def _scope_note(question: str, plan: Plan, history: Sequence[Any] | None) -> str:
    """«¿cómo va?» / «estoy perdido, qué hago»: no metric and no perimeter; the answer is the whole close and says so (qset S257, S133)."""
    if history or not R.is_scopeless_status(question) or plan.perimeter.block or plan.perimeter.filters:
        return ""
    if plan.intent in ("valor", "acciones"):
        return "\n\n*Asumo el cierre completo, sin filtrar por bloque, cluster ni cliente; dime tu perímetro o la métrica que te interesa y lo acoto.*"
    return ""


def _year_note(question: str, plan: Plan) -> str:
    """«ventas de este año» answered with the loaded close: it says why that is the year to date (K-075)."""
    if plan.intent in DATA_INTENTS and R.mentions_current_year(question) and R.current_period_only(question):
        return "\n\n*Entiendo «este año» como el año fiscal en curso: el cierre cargado (Sep FY27) es su primer mes, así que el acumulado del año coincide con el mes.*"
    return ""


def _small_accounts_note(plan: Plan, question: str) -> str:
    """«¿y sin contar pequeñas cuentas?» after a ranking of clients: the same ranking, which never counted them."""
    from app.agents.consulta.v2.followup import _SMALL_ACCOUNTS

    if (
        _SMALL_ACCOUNTS.match(question or "")
        and plan.intent in ("ranking_desviacion", "comparacion", "detalle")
        and R.CLIENT_DIM in (plan.group_by or [])
    ):
        return "\n\n*Las pequeñas cuentas (clientes sin asignar) ya quedaban fuera de este ranking: es el mismo resultado.*"
    return ""


def _ambiguity(plan: Plan, question: str, data: DataAccess) -> str:
    note = ambiguity_note(plan, question, data)
    return f"\n\n{note}" if note else ""


def _with_timeout_retry(
    go: Callable[[str, float], tuple[str, float | None]], log: StepLog, meta: dict[str, Any],
    remaining: Callable[[], float],
) -> Callable[[str, float], tuple[str, float | None]]:  # fmt: skip
    """Planner call with ONE automatic retry on timeout (review A5). Every timeout is logged; a second one
    propagates as `LlmTimeout` (the pipeline answers with the «divide la pregunta» message)."""

    def wrapped(user: str, to: float) -> tuple[str, float | None]:
        for attempt in range(L.PLANNER_RETRIES + 1):
            t0 = time.monotonic()
            try:
                return go(user, min(to, L.PLANNER_ATTEMPT_S[min(attempt, len(L.PLANNER_ATTEMPT_S) - 1)]))
            except L.LlmTimeout as e:
                meta["planner_timeouts"] = meta.get("planner_timeouts", 0) + 1
                will_retry = attempt < L.PLANNER_RETRIES and remaining() >= 10
                log.step(
                    "planner_timeout", {"attempt": attempt}, {"retry": will_retry}, _ms(t0), error=str(e)
                )
                if not will_retry:
                    raise
        raise AssertionError("unreachable")  # pragma: no cover

    return wrapped


def _final_meta(meta: dict[str, Any], cost: list[float], t_start: float) -> dict[str, Any]:
    meta["latency_s"] = round(time.monotonic() - t_start, 2)
    meta["cost_usd"] = round(cost[0], 5)
    return meta


def _finish(
    md: str, comps: list[Component], plan: Plan | None, log: StepLog, meta: dict[str, Any], cost: list[float],
    t_start: float, verified: bool, reasons: list[str],
) -> AskResult:  # fmt: skip
    _final_meta(meta, cost, t_start)
    return _result(md, comps, plan, log, meta, verified, reasons)


def _write_and_verify(
    question: str, plan: Plan, evidence: Evidence, findings: list[Finding], comps: list[Component],
    choices: list[ComponentChoice], llm: Any, log: StepLog, meta: dict[str, Any], cost: list[float],
    t_start: float, remaining: Callable[[], float], footer: str = "", data: Any = None, history: Any = None,
    prev_plan: Plan | None = None,
) -> AskResult:  # fmt: skip
    wllm = llm(
        writer_system_prompt(),
        os.environ.get("SPP_CONSULTA_MODEL", DEFAULT_MODEL),
        L.WRITER_BUDGET_USD,
        L.WRITER_TIMEOUT_S,
        "writer",
    )
    repair: str | None = None
    md, ver = "", None
    fixed = (
        condition_answer(plan, findings)
        or euros_answer(question, plan, evidence)
        or missing_cci_answer(plan, findings)
        or no_bd_plan_answer(plan, findings)
        or bw_variants_answer(plan, findings)
        or backlog_vs_plan_answer(question, plan, evidence)
        or owners_answer(plan, findings)
        or agenda_answer(plan, findings)
        or alert_pair_answer(plan, findings)
        or reconciliation_answer(plan, findings)
        or (engine_text(plan, findings) if plan.intent in WRITERLESS_INTENTS else None)
    )  # the engine's own sentence: no writer call (latency + no truncation / invented limitations)
    for attempt in range(1 if fixed else 2):
        t0 = time.monotonic()
        if fixed:
            prompt, md = "", fixed
        else:
            prompt = writer_user_prompt(question, plan, evidence, findings, choices, repair=repair)
            try:
                md, _ = wllm(prompt, L.WRITER_TIMEOUT_S)
            except L.LlmTimeout:  # a stalled writer (qset M27.T1, M35.T1: «tiempo de espera agotado (40 s)»): the engine's own sentences
                log.step("writer_timeout", {"attempt": attempt}, None, 0)
                md = engine_text(plan, findings) or ""
                if not md:
                    raise
                meta["writer_timeout"] = True
        md = ensure_components_placed(
            SPP_DATA_TAG.sub("", md), comps
        )  # the untrusted-label fence never reaches the user
        log.step("writer", prompt, md, _ms(t0), attempt=attempt, deterministic=bool(fixed))
        t0 = time.monotonic()
        ver = _verify(md, plan, evidence, findings, comps, question)
        sem = SC.check(
            question, plan, md, data, history, comps, findings, evidence, prev_plan
        )  # g18 + bank 2026-10-28 checks
        if sem:
            ver.reasons = [*ver.reasons, *sem]
            ver.ok = False
        log.step("verifier", md, {"ok": ver.ok, "reasons": ver.reasons}, _ms(t0))
        if ver.ok or remaining() < 12:
            break
        repair = "; ".join(ver.reasons)
        meta["writer_repaired"] = True
    assert ver is not None
    if not ver.ok and not fixed and (fb := engine_text(plan, findings)):
        # the writer failed twice: the engine's own sentences (verified like any answer) beat «no he podido verificar»
        fb_md = ensure_components_placed(fb, comps)
        fb_ver = _verify(fb_md, plan, evidence, findings, comps, question)
        fb_sem = SC.check(question, plan, fb_md, data, history, comps, findings, evidence, prev_plan)
        log.step("writer", "", fb_md, 0, attempt=2, deterministic=True, fallback=True)
        log.step(
            "verifier", fb_md, {"ok": fb_ver.ok and not fb_sem, "reasons": [*fb_ver.reasons, *fb_sem]}, 0
        )
        if fb_ver.ok and not fb_sem:
            meta["writer_fallback"] = True
            meta["writer_rejected"] = list(ver.reasons)  # why the writer's prose was not shown
            md, ver = fb_md, fb_ver
    registry = {c["id"]: c for c in comps}
    shown = [registry[i] for i in ver.component_ids]
    notes = [f.data["excluded_note"] for f in findings if f.data.get("excluded_note")]
    if notes and notes[0] not in md:
        md = (
            md.rstrip() + "\n\n" + notes[0]
        )  # engine-written (fact displays), same figure the evidence carries
    md = md.rstrip() + footer  # deterministic perimeter line, added AFTER verification (never by the LLM)
    return _finish(md, shown, plan, log, meta, cost, t_start, ver.ok, ver.reasons)
