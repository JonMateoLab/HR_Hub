"""Planner (step 1): question + history + portal context -> validated Plan.

The LLM only produces JSON. Validation is deterministic against the semantic layer: metrics and dimensions
resolve through `catalog` (synonyms), filter values through `DataAccess.canonical_filters` (client aliases),
intent-specific rules (bridge metrics, additive composition). One repair round with the exact error; after that
the pipeline answers "no entendí" (never guesses). A period other than the loaded one -> `sin_fuente`.

TRACE: REQ FR-11 (TDS §7); ADR-0010, ADR-0025
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Sequence
from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from app.agents.consulta import catalog as C
from app.agents.consulta.semantic import fold, load_semantic_layer
from app.agents.consulta.v2 import blocks as B
from app.agents.consulta.v2 import entities as E
from app.agents.consulta.v2 import guards as G
from app.agents.consulta.v2 import rules as R
from app.agents.consulta.v2 import semcheck as SC
from app.agents.consulta.v2.perimeter import (
    adapt_group_by,
    drop_small_accounts_filter,
    drop_small_accounts_split_filter,
    exclude_small_accounts,
    normalize_industry_filters,
    repair_perimeter,
    repoint_misplaced_clients,
)
from app.agents.consulta.v2.vocab import render_planner_vocabulary
from app.analysis.contracts import DATA_INTENTS, Perimeter, Plan
from app.analysis.data_access import DataAccess, DataError
from app.analysis.requester import RECONCILIATION_TOPIC, bridge_columns, request_for

PROMPT_DIR = Path(__file__).resolve().parent.parent / "prompts" / "v2"
MAX_HISTORY_TURNS = 4
MAX_ANSWER_CHARS = 500
_CURRENT_PERIOD_WORDS = {
    "",
    "actual",
    "current",
    "este mes",
    "esta carga",
    "cierre",
    "cierre actual",
    "ahora",
    "none",
    "null",
}
_OTHER_PERIOD_PATTERNS = re.compile(
    r"mes (pasado|anterior)|año (pasado|anterior)|ytd|\bfy2[0-69]\b|\bq[234]\b", re.I
)


_VS_PLAN_WORDS = re.compile(r"plan|presupuesto|budget|desviaci[oó]n\s+vs", re.I)


class PlanError(ValueError):
    """The plan is not valid against the semantic layer; the message goes back to the LLM verbatim (repair)."""


_PROMPTS: dict[str, str] = {}


def planner_system_prompt(data: DataAccess | None = None) -> str:
    """Prompt v2 with the vocabulary rendered from the semantic layer (+ measured values of the loaded data)."""
    key = data.load_id if data is not None else "-"
    if key not in _PROMPTS:
        raw = (PROMPT_DIR / "planner.md").read_text(encoding="utf-8")
        body = re.sub(r"\A---\n.*?\n---\n", "", raw, flags=re.S)
        values_fn = getattr(data, "dimension_values", None)
        _PROMPTS[key] = body.replace("{{VOCABULARIO}}", render_planner_vocabulary(values_fn)).strip()
    return _PROMPTS[key]


def planner_user_prompt(
    question: str, context: dict[str, Any] | None, history: Sequence[Any] | None, repair: str | None = None
) -> str:
    parts: list[str] = []
    if context:
        ctx = ", ".join(f"{k}: {v}" for k, v in context.items() if v)
        if ctx:
            parts.append(f"<contexto_portal>{ctx}</contexto_portal>")
    turns = [_turn(t) for t in (history or [])][-MAX_HISTORY_TURNS:]
    if turns:
        lines = []
        for i, (q, a, plan) in enumerate(turns):
            lines.append(f"P: {q}")
            if a:
                lines.append(f"R: {_prose(a)[:MAX_ANSWER_CHARS]}")
                foot = _FOOTER.search(a)
                if foot:
                    lines.append(f"Perímetro de esa respuesta: {foot.group(1)}")
            if plan and i == len(turns) - 1:
                lines.append(f"Plan de esa respuesta: {json.dumps(plan, ensure_ascii=False)}")
        parts.append("<conversacion_previa>\n" + "\n".join(lines) + "\n</conversacion_previa>")
    parts.append(f"Pregunta: {question}")
    if repair:
        parts.append(f"Tu plan anterior no es válido: {repair}\nCorrígelo y devuelve SOLO el JSON.")
    return "\n\n".join(parts)


_FOOTER = re.compile(r"\*Perímetro: (.+?)\*")
_UI_FENCE = re.compile(r"```ui.*?```", re.S)


def _prose(answer_md: str) -> str:
    """The answer without ui fences, the perimeter footer and spp_data fences (the footer is passed apart)."""
    t = _UI_FENCE.sub("", answer_md)
    return _FOOTER.sub("", t).replace("<spp_data>", "").replace("</spp_data>", "").strip()


def _carried_filters(history: Sequence[Any] | None) -> dict[str, Any]:
    """Perimeter filters of the previous turn's plan (the conversation's perimeter), {} when unknown."""
    if not history:
        return {}
    plan = _turn(history[-1])[2]
    try:
        return dict(Plan.model_validate(plan).perimeter.filters) if plan else {}
    except ValidationError:
        return {}


def _prev_group_dims(history: Sequence[Any] | None) -> tuple[str, ...]:
    """Dimensions the previous answer listed by group: a follow-up may take one of those groups as its perimeter."""
    if not history:
        return ()
    plan = _turn(history[-1])[2]
    try:
        p = Plan.model_validate(plan) if plan else None
        req = request_for(p) if p is not None and p.intent in DATA_INTENTS else None
    except (ValidationError, ValueError):
        return ()
    return tuple(req.group_by) if req is not None and req.group_by else ()


def _turn(t: Any) -> tuple[str, str | None, dict[str, Any] | None]:
    """(question, answer_md, plan of that answer when known). History items: (q, a[, plan]) or dicts."""
    if isinstance(t, dict):
        return str(t.get("question", "")), t.get("answer_md"), t.get("plan")
    return str(t[0]), (t[1] if len(t) > 1 else None), (t[2] if len(t) > 2 else None)


def extract_json(text: str) -> dict[str, Any]:
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t, flags=re.S)
    start, end = t.find("{"), t.rfind("}")
    if start < 0 or end <= start:
        raise PlanError("la respuesta no es un objeto JSON")
    try:
        obj = json.loads(t[start : end + 1])
    except ValueError as e:
        raise PlanError(f"JSON inválido: {e}") from e
    if not isinstance(obj, dict):
        raise PlanError("la respuesta no es un objeto JSON")
    return obj


def _period_is_loaded(period: str | None, data: DataAccess) -> bool:
    p = fold(period or "")
    if p in _CURRENT_PERIOD_WORDS:
        return True
    if _OTHER_PERIOD_PATTERNS.search(p):
        return False
    toks = data.period_tokens()
    words = set(re.findall(r"[a-záéíóú0-9]+", p))
    return bool(words & toks) and not (
        words & {"oct", "octubre", "nov", "dic", "ago", "agosto", "jul", "julio"}
    )


def _no_source_topic(question: str) -> str | None:
    q = fold(question)
    for n in load_semantic_layer().no_source:
        for syn in n.synonyms:
            if re.search(rf"(?<!\w){re.escape(fold(syn))}(?!\w)", q):
                return n.topic
    if re.search(r"mes (pasado|anterior)|año (pasado|anterior)", q):
        return "otros periodos"
    return None


def _acciones_plan(plan: Plan, question: str, data: DataAccess) -> Plan:
    """Action questions answer for a perimeter: the Responsable block named in the question (or the one the plan
    carries), else the whole close. The block resolves to its Sub-Ind set exactly like the lenses."""
    try:
        block, raw_filters = B.split_block(plan.perimeter.filters, question, plan.perimeter.block)
        block = block or B.code_token_in(question)
        filters = data.canonical_filters(normalize_industry_filters(raw_filters, question))
        if block:
            filters = B.apply_block(block, filters, data)
    except (C.ToolError, DataError) as e:
        raise PlanError(str(e)) from e
    return plan.model_copy(
        update={"intent": "acciones", "metrics": [], "group_by": None, "condition": None, "derive": None,
                "perimeter": Perimeter(block=block, filters=filters)}
    )  # fmt: skip


_NOT_ASSIGNED = re.compile(r"\bnot\s+assigned\b", re.I)


def _catalog_reroute(plan: Plan, question: str, data: DataAccess) -> Plan:
    """Denial gate (R6 P6): a plan that denies («sin fuente» / «fuera de alcance») is allowed only when the semantic
    catalog has nothing for the question. The catalog knows: the backlog quarter columns, the reconciliation report,
    the whole-close overview of a scope-less «¿cómo vamos?». Each is a typed plan the engine answers, so the denial
    is owned here, not by the LLM planner's fallback."""
    if R.is_reconciliation_question(question):
        return Plan(intent="calidad", topic=RECONCILIATION_TOPIC, follow_up_of=plan.follow_up_of)
    if R.is_scopeless_status(question):
        return Plan(
            intent="valor", metrics=[], follow_up_of=plan.follow_up_of
        )  # the overview of the whole close, said so
    if R.wants_backlog_by_quarter(question):
        per = plan.perimeter
        if not (per.filters or per.block):
            from app.agents.consulta.v2 import pairs as PA

            try:
                named = PA._mentions(question, data)
            except (DataError, C.ToolError):
                named = []
            if len(named) == 1:
                per = named[0].perimeter
        return Plan(
            intent="composicion",
            metrics=list(R.BACKLOG_QUARTERS),
            perimeter=per,
            follow_up_of=plan.follow_up_of,
        )
    return plan


def validate_plan(
    raw: dict[str, Any],
    question: str,
    data: DataAccess,
    *,
    lfy_trusted: bool = False,
    carried: dict[str, Any] | None = None,
    prev_groups: Sequence[str] = (),
) -> Plan:
    """`carried` = the perimeter filters of the previous turn's plan: a follow-up inherits them, so they need no
    support in its own words (bank baseline 2026-10-28, P3)."""
    try:
        plan = Plan.model_validate(raw)
    except ValidationError as e:
        msgs = "; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors()[:4])
        raise PlanError(
            f"esquema inválido ({msgs}). Intenciones válidas: {', '.join(Plan.model_fields['intent'].annotation.__args__)}"
        ) from e  # type: ignore[union-attr]
    if plan.intent in ("sin_fuente", "fuera_de_alcance"):
        plan = _catalog_reroute(plan, question, data)
    if (
        plan.intent in DATA_INTENTS
        and _NOT_ASSIGNED.search(question or "")
        and R.CLIENT_DIM not in plan.perimeter.filters
    ):
        # «Not Assigned» is a client value of Book1 (the rows without client, K-074), not a classification: the plan
        # of its rows, never a breakdown by another dimension (R6 P12, qset2 S153)
        fam = R.question_families(question) & {"sales", "revenue"}
        ms = (
            [f"{m} Plan" for m in ("Sales", "Revenue") if not fam or m.casefold() in fam]
            if re.search(r"\bplan\b", question or "", re.I)
            else None
        )
        plan = plan.model_copy(
            update={
                "intent": "valor" if ms else plan.intent,
                "metrics": ms or plan.metrics,
                "group_by": None if ms else plan.group_by,
                "perimeter": Perimeter(filters={R.CLIENT_DIM: "Not Assigned"}),
            }
        )
    if R.wants_bw_variants(question) and plan.intent not in ("alertas", "acciones", "calidad", "definicion"):
        base = "Sales" if R.question_families(question) == {"sales"} else "Revenue"
        plan = Plan(  # both variants of B/(W) side by side: a deterministic reading, whatever the LLM planned
            intent="valor", metrics=[f"{base} B/(W) Plan", f"{base} B/(W) Plan Operations"],
            perimeter=plan.perimeter, follow_up_of=plan.follow_up_of,
        )  # fmt: skip
    if (
        plan.intent == "sin_fuente"
        and (plan.topic or "").casefold() in ("", "otros periodos")
        and R.current_period_only(question)
        and _period_is_loaded(plan.period, data)
    ):
        raise PlanError(
            "«este mes» / «actual» es el cierre cargado (Sep FY27), no otro periodo: planifica la pregunta con sus "
            "métricas y su perímetro (period = null), nunca `sin_fuente`"
        )
    if (
        plan.intent == "definicion"
        and plan.metrics
        and not R.asks_definition(question)
        and not G.is_overview(question)
    ):
        plan = plan.model_copy(
            update={"intent": "valor"}
        )  # «Sales B/(W) Plan estándar de SPP» asks the VALUE, not its definition
    if (
        plan.intent in ("sin_fuente", "fuera_de_alcance")
        and R.wants_euros(question)
        and (fam_e := R.question_families(question)) - {"margin", "b2b"}
    ):
        # «backlog en euros» / «LS a millones … en euros con el cambio de hoy» is no missing source and no out-of-scope: the k$
        # figure of its perimeter, with the honest «no hago conversión» (qset S173, S283)
        e_metric = (
            "Total Backlog"
            if "backlog" in fam_e
            else "Missing Revenues"
            if "missing" in fam_e
            else "Sales"
            if fam_e == {"sales"}
            else "Revenue"
        )
        per = plan.perimeter
        if not (per.filters or per.block):
            from app.agents.consulta.v2 import pairs as PA

            try:
                named = PA._mentions(question, data)
            except (DataError, C.ToolError):
                named = []
            if len(named) > 1:
                raise PlanError("«en euros» pide una cifra de un solo perímetro: nombra solo uno")
            per = named[0].perimeter if named else per
        plan = Plan(intent="valor", metrics=[e_metric], perimeter=per, follow_up_of=plan.follow_up_of)
    if R.is_action_question(question) and plan.intent not in ("alertas", "calidad", "definicion"):
        return _acciones_plan(
            plan, question, data
        )  # «¿qué debería hacer esta semana…?» is never out of scope
    if plan.intent == "alertas" and (sev := R.severity_in(question)) and plan.severity is None:
        plan = plan.model_copy(update={"severity": sev})
    if plan.intent == "alertas" and plan.alert_family is None and (fam := R.alert_family_in(question)):
        plan = plan.model_copy(
            update={"alert_family": fam}
        )  # «cuántas alertas de missing rev»: that rule's alerts
    if plan.intent == "acciones":
        return _acciones_plan(plan, question, data)
    # deterministic guards (semantic layer): other period / no-source topic override the LLM's intent.
    # «frente al año pasado / vs LFY» is the vs-LFY comparison of the loaded close, never another period.
    lfy = G.is_lfy_comparison(question)
    if lfy and plan.intent == "sin_fuente" and (plan.topic or "otros periodos") == "otros periodos":
        raise PlanError(
            "«año pasado / LFY / vs PY» tras una comparación es la comparación vs LFY del cierre cargado (columnas "
            "Prior Year: CCI% LFY, CCI% B/(W) LFY, Rev GILC%), no otro periodo: usa intent `valor` con esas métricas"
        )
    if lfy and G.period_is_lfy(plan.period):
        plan = plan.model_copy(update={"period": None})
    topic = _no_source_topic(G.strip_lfy(question) if lfy else question)
    if (
        plan.intent == "sin_fuente"
        and not topic
        and (plan.topic or "").strip().casefold() not in ("", "otros periodos")
        and plan.topic
    ):
        # «¿Cómo está Sanofi?» planned as «sin fuente» with the client as topic: a client of the close is data, never «sin fuente»
        # (qset S266: verified «este extracto no incluye ese dato» about a client with 3.246,19 k$ of Revenue)
        try:
            got = data.canonical_filters({"Master Client Level 1 Name": plan.topic})
        except (DataError, C.ToolError):
            got = None
        if got:
            return Plan(
                intent="valor",
                metrics=list(G.OVERVIEW_METRICS),
                perimeter=Perimeter(filters=got),
                follow_up_of=plan.follow_up_of,
            )
    if plan.intent not in ("sin_fuente", "fuera_de_alcance") and (
        topic or not _period_is_loaded(plan.period, data)
    ):
        plan = plan.model_copy(update={"intent": "sin_fuente", "topic": topic or "otros periodos"})
    if plan.intent in ("sin_fuente", "fuera_de_alcance"):
        return plan.model_copy(update={"metrics": [], "group_by": None})
    if plan.versus:  # a comparison of two named perimeters (pairs.py): both sides are already canonical
        try:
            pair_metrics = [C.resolve_metric(m).key for m in plan.metrics]
        except C.ToolError as e:
            raise PlanError(str(e)) from e
        return plan.model_copy(update={"intent": "comparacion", "metrics": pair_metrics, "group_by": None})
    try:
        metrics = [C.resolve_metric(m).key for m in plan.metrics]
        group_by = [C.resolve_dimension(d, None, for_group=True) for d in plan.group_by or []]
        if plan.intent not in ("alertas", "calidad", "definicion", "sin_fuente", "fuera_de_alcance"):
            fixed = R.fix_metrics(
                question, metrics
            )  # «año en curso», «BD sobre Revenue», «cumplimiento del plan»…
            if (
                R.wants_euros(question)
                and plan.intent == "valor"
                and metrics
                and R.plan_families(metrics) <= {"revenue", "sales"}
            ):
                base = "Sales" if R.plan_families(metrics) == {"sales"} else "Revenue"
                fixed = [
                    base,
                    f"{base} Restated",
                ]  # no conversion: both figures, each in its own currency (AD-14)
            if fixed != metrics:
                metrics = [C.resolve_metric(m).key for m in fixed]
                if R.is_attainment(question):
                    plan = plan.model_copy(update={"intent": "detalle" if plan.group_by else "valor"})
        # Responsable blocks / cuentas paralelas: resolved to their Sub-Ind set exactly like the lenses
        block, raw_filters = B.split_block(plan.perimeter.filters, question, plan.perimeter.block)
        # industry words are Sub-CG values (lenses), not the PRD Industry field, unless the user names the field
        filters = repoint_misplaced_clients(drop_small_accounts_split_filter(raw_filters, question), data)
        if (
            plan.intent in ("valor", "comparacion", "composicion", "detalle", "ranking_desviacion")
            and not plan.versus
        ):
            filters = E.repair_filters(
                filters, question, carried, data
            )  # ISSUE-035: «sin Portugal», «Sanofy y Novatis»
        filters = data.canonical_filters(normalize_industry_filters(filters, question))
        filters = repair_perimeter(
            filters, question, carried, data
        )  # no Top Client from «top 3 clientes», no invented MM
        if (
            carried
            and not filters
            and not block
            and R.refers_to_previous(question)
            and plan.intent in ("valor", "detalle", "comparacion", "composicion")
        ):
            filters = dict(
                carried
            )  # «¿cuánto tiene exactamente?»: still the perimeter the conversation was on
        excl_small = False
        if R.asks_small_share_of_gap(question) and plan.intent in (
            "valor",
            "comparacion",
            "composicion",
            "detalle",
            "ranking_desviacion",
        ):
            plan = plan.model_copy(
                update={
                    "intent": "puente_desviacion",
                    "metrics": ["Sales" if R.question_families(question) == {"sales"} else "Revenue"],
                    "group_by": None,
                }
            )
            filters = drop_small_accounts_filter(filters)
        elif R.excludes_small_accounts(question) and plan.intent in (
            "valor",
            "comparacion",
            "composicion",
            "detalle",
            "ranking_desviacion",
        ):
            filters, excl_small = exclude_small_accounts(filters, data)
            if (
                excl_small
                and plan.group_by
                and not (G.infer_group_by(question) or re.search(r"\bcada\b|\bpor\b", question, re.I))
            ):
                plan = plan.model_copy(
                    update={"intent": "valor", "group_by": None, "n": None}
                )  # «Revenue total sin…» is ONE figure
        if block:
            filters = B.apply_block(block, filters, data)
        intent = plan.intent
        order, n = plan.order, plan.n
        cond, derive = plan.condition, plan.derive
        lfy_done = False
        if (
            (G.is_lfy_comparison(question) or lfy_trusted)
            and not R.has_lfy_predicate(question)
            and intent
            not in (
                "alertas",
                "calidad",
                "definicion",
            )
        ):
            fix = None if lfy_trusted else R.fix_lfy(question, intent, metrics, group_by, order, n)
            if fix is not None:
                lfy_done = True
                intent, group_by, order, n = (
                    fix.intent,
                    fix.group_by or group_by,
                    fix.order or order,
                    fix.n or n,
                )
                if intent == "valor" and _VS_PLAN_WORDS.search(question):
                    metrics = [*[m for m in metrics if not R.is_lfy_metric(m)], *fix.metrics]
                else:
                    metrics = list(fix.metrics)
        why_gap = R.is_why_gap_question(question) and intent in (
            "valor",
            "comparacion",
            "ranking_desviacion",
            "detalle",
            "composicion",
            "puente_desviacion",
            "causas",
        )
        if (
            not why_gap
            and R._WHY_Q.search(question)
            and "missing" in R.question_families(question)
            and not (R.question_families(question) & {"margin", "sales", "b2b", "backlog"})
            and intent
            in (
                "valor",
                "comparacion",
                "ranking_desviacion",
                "detalle",
                "composicion",
                "causas",
                "puente_desviacion",
            )
        ):  # «¿Por qué tenemos tanto Missing Rev?»: the package says WHERE it sits (by Service Group), never the Revenue bridge (S108)
            intent, metrics, group_by, cond, order, n, derive = (
                "composicion",
                ["Missing Revenues"],
                ["Service Group"],
                None,
                None,
                None,
                None,
            )
        if why_gap and intent in ("valor", "comparacion", "ranking_desviacion", "detalle", "composicion"):
            fam_q = R.question_families(question)
            if "margin" in fam_q and not ({"revenue", "sales"} & fam_q):
                intent, metrics = "causas", ["CCI%"]
            else:  # the gap of Revenue / Sales: small accounts first, then groups (the bridge), never a client list
                intent, metrics = (
                    "puente_desviacion",
                    ["Sales" if R.plan_families(metrics) == {"sales"} else "Revenue"],
                )
            named_dim = G.infer_group_by(question)
            group_by, cond, order, n = ([named_dim] if named_dim else None), None, None, None
        elif (
            why_gap
            and intent == "causas"
            and R.names_margin(question)
            and not ({"revenue", "sales"} & R.question_families(question))
        ):
            metrics = ["CCI%"]  # a margin drop: its drivers and its clients by CCI% vs plan
        if R.wants_backlog_by_quarter(question) and intent not in (
            "alertas",
            "calidad",
            "definicion",
            "acciones",
        ):
            intent, metrics, derive, group_by, order, n, cond = (
                "composicion",
                list(R.BACKLOG_QUARTERS),
                "backlog_trimestres",
                None,
                None,
                None,
                None,
            )
        elif not lfy_done and not why_gap and intent not in ("alertas", "calidad", "definicion"):
            new_cond = R.parse_condition(question)
            cond = new_cond or cond
            if (
                cond is not None
                and new_cond is None
                and plan.follow_up_of
                and intent == "ranking_desviacion"
                and plan.n
            ):
                pass  # «los 3 mayores de esos»: the previous condition (the set) with its new top-N and order
            elif cond is not None:
                small_n = R.wants_smallest_with_something(question)
                intent, metrics, order, n = (
                    "ranking_desviacion",
                    [cond.metric],
                    ("asc" if cond.op in ("<", "<=") or small_n else "desc"),
                    small_n,
                )
                group_by = group_by or [R.rank_dimension(question) or R.CLIENT_DIM]
                group_by = [C.resolve_dimension(d, None, for_group=True) for d in group_by]
            elif R.wants_backlog_months(question):
                total = bool(R._TOTAL_WORD.search(question)) and not R._CURRENT_FY.search(question)
                intent, metrics, derive, group_by = (
                    "valor",
                    [
                        *(["Total Backlog"] if total else []),
                        "Current FY Backlog",
                        "Revenue",
                    ],  # «en total y cuántos meses»
                    "backlog_meses",
                    None,
                )
        if (
            len(metrics) == 1
            and intent == "detalle"
            and R.fix_metrics(question, metrics) == metrics
            and not G.asks_for_table(question)
        ):
            intent = G.group_intent(metrics)  # one metric by group is a composition / comparison, not a table
        if intent == "valor" and metrics and not derive and not lfy_done:
            metrics = [C.resolve_metric(m).key for m in G.expand_metrics(metrics, question)]
        if (
            intent == "valor"
            and not derive
            and not lfy_done
            and G.is_overview(question)
            and (block or filters or not metrics)
        ):
            metrics = list(G.OVERVIEW_METRICS)
        if order == "abs" and not lfy_done and cond is None and not R.wants_abs(question):
            order = "asc" if intent == "ranking_desviacion" and metrics and "B/(W)" in metrics[0] else None
        if intent == "valor" and group_by and metrics and not derive and not lfy_done:
            intent = G.group_intent(
                metrics
            )  # a grouped value question is a composition / comparison / detail
            metrics = metrics[:1] if intent != "detalle" else metrics
        if intent in ("valor", "composicion", "comparacion") and not group_by and metrics and not derive:
            inferred = G.infer_group_by(question)
            if inferred:
                group_by = [inferred]
                if intent == "valor":
                    intent = G.group_intent(metrics)
                    metrics = metrics[:1] if intent != "detalle" else metrics
        if group_by and intent in ("comparacion", "composicion", "valor") and G.asks_for_table(question):
            intent = "detalle"  # «dame una tabla de X y Y por Z»: every metric named, as a table
            metrics = [
                C.resolve_metric(m).key for m in G.merge_metrics(metrics, G.metrics_in_question(question))
            ]
        if group_by and intent in ("comparacion", "composicion", "valor") and not lfy_done and not derive:
            named = G.requested_metrics(question)
            if (
                len(named) >= 2
            ):  # «Revenue y CCI% por cluster»: every requested metric, as a table (fit audit #5)
                intent = "detalle"
                metrics = [C.resolve_metric(m).key for m in G.merge_metrics(metrics, named)]
                n = None
        if (
            R.asks_shares(question)
            and group_by
            and intent in ("comparacion", "detalle", "valor", "composicion")
            and metrics
            and not lfy_done
            and not derive
            and cond is None
            and not R.is_attainment(question)
            and C.resolve_metric(metrics[0]).unit in ("k$", "k€")
        ):
            intent, metrics, n = (
                "composicion",
                metrics[:1],
                None,
            )  # «mix» / «reparto» = the shares of an additive total
            if not R.question_families(question) and not plan.follow_up_of and not carried:
                metrics = [
                    "Revenue"
                ]  # no metric named: Revenue, the default of the close (the planner picked Sales in 1 of 2 runs)
        if group_by:
            group_by = adapt_group_by(
                group_by, filters, question, carried
            )  # «por cluster» in Mid Market = MM-Cluster
            C.check_grouping(group_by, filters)
    except (C.ToolError, DataError) as e:
        raise PlanError(str(e)) from e
    plan = plan.model_copy(
        update={"intent": intent, "order": order, "n": n, "condition": cond, "derive": derive}
    )
    if (
        intent == "ranking_desviacion"
        and plan.order == "desc"
        and not lfy_done
        and cond is None
        and G.wants_worst_first(question, metrics)
    ):
        plan = plan.model_copy(
            update={"order": "asc"}
        )  # «con más desviación» = peores primero (prompt rule 2)
    lens = plan.perimeter.lens
    if lens and plan.intent != "alertas":
        raise PlanError(
            f"lens '{lens}' solo vale para alertas: expresa el perímetro con perimeter.filters "
            "(p. ej. Top Clients = Sub-CG 'Top Client', Mid Market = Segment 'MM-PRD')"
        )
    if lens and lens not in _lens_ids():
        raise PlanError(f"lens desconocida: '{lens}'. Lentes: {', '.join(sorted(_lens_ids()))}")
    if (
        plan.intent
        in ("valor", "comparacion", "ranking_desviacion", "puente_desviacion", "composicion", "definicion")
        and not metrics
    ):
        if plan.intent == "definicion" or plan.intent == "composicion":
            raise PlanError("falta `metrics`")
        # valor / comparacion / ranking: defaults live in the requester; puente defaults to Revenue
    if plan.intent == "puente_desviacion" and metrics and bridge_columns(metrics[0]) is None:
        raise PlanError(
            "puente_desviacion solo admite Revenue, Sales o Contract CI; para otras métricas usa comparacion o ranking_desviacion"
        )
    if plan.intent == "composicion" and metrics:
        m = C.resolve_metric(metrics[0])
        if m.unit not in ("k$", "k€"):
            raise PlanError(f"composicion solo admite métricas aditivas en k$/k€; '{m.key}' es {m.unit}")
    if plan.intent == "comparacion" and group_by is not None and not group_by:
        raise PlanError("comparacion necesita group_by")
    final = plan.model_copy(
        update={
            "metrics": metrics,
            "group_by": group_by or None,
            "perimeter": Perimeter(lens=lens, filters=filters, block=block, excludes_small=excl_small),
        }
    )
    if (
        not lfy_trusted
        and final.intent in DATA_INTENTS
        and (
            why := [
                *SC.plan_reasons(question, final, True),
                *SC.perimeter_reasons(question, final, None, data, carried or {}, prev_groups),
            ]
        )
    ):
        # g18 (c): the plan answers another metric than the question names; bank 2026-10-28 (i): it carries a filter
        # nobody asked for. The planner repairs it with the exact reason (one planner call instead of a doomed writer).
        raise PlanError("; ".join(why))
    return final


@lru_cache(maxsize=1)
def _lens_ids() -> frozenset[str]:
    from app.api.lenses import load_lenses

    return frozenset(load_lenses())


Llm = Callable[[str, float], tuple[str, float | None]]  # (user_prompt, timeout) -> (text, cost)


def plan_question(
    question: str,
    context: dict[str, Any] | None,
    history: Sequence[Any] | None,
    data: DataAccess,
    llm: Llm,
    timeout: float,
) -> tuple[Plan | None, dict[str, Any]]:
    """Plan (None = «no entendí») and a trace {calls, cost, repaired, error}. LLM errors propagate."""
    trace: dict[str, Any] = {"calls": 0, "cost": 0.0, "repaired": False, "error": None}
    repair: str | None = None
    carried, prev_groups = _carried_filters(history), _prev_group_dims(history)
    for attempt in range(2):
        text, cost = llm(planner_user_prompt(question, context, history, repair), timeout)
        trace["calls"] += 1
        trace["cost"] += cost or 0.0
        try:
            return validate_plan(
                extract_json(text), question, data, carried=carried, prev_groups=prev_groups
            ), trace
        except PlanError as e:
            repair = str(e)
            trace.update(repaired=attempt == 0, error=repair)
    return None, trace
