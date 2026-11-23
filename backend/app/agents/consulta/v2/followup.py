"""Deterministic follow-ups: the two shapes that a Haiku planner got wrong (battery 2026-10-27, g16).

  R1 perimeter swap  «¿y JMP?», «¿y en Portugal?», «¿y el bloque NS?»: keep intent + metrics + dimension of the
     previous plan, swap ONLY the perimeter (a Responsable block or an industry word).
  R3 regroup         «¿y por Sub-CG?», «ahora por cluster»: keep intent + metrics + comparison (plan / LFY) + order +
     perimeter of the previous plan, change ONLY the group_by.
  R2 client drill    «¿y por cliente?»: the SAME metric and the SAME perimeter of the previous answer, listed by client
     (never the first row of the previous table as a new perimeter: that is how «por cliente» after a portfolio
     breakdown became Portfolio = PTF.JMP). «¿qué clientes lo explican?» (a singular referent) still takes the subject
     of the previous answer (its worst group) as the perimeter, one level down.
  R4 small accounts  «quítame las pequeñas cuentas», «sin las pequeñas cuentas»: the same perimeter as the bridge
     (total gap = small accounts + performance); the answer says when the perimeter has none (bank 2026-10-28, P2).

Both start from the PLAN of the previous answer (persisted in the turn's tool_calls; when the caller has none, the
previous question is re-planned once). Anything that does not match, or does not validate, returns None and the LLM
planner handles the question as before.

TRACE: REQ FR-11 (TDS §7); ADR-0025; battery 2026-10-27 (g16) cases 3, 4
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from typing import Any

from app.agents.consulta import catalog as C
from app.agents.consulta.semantic import fold, load_semantic_layer
from app.agents.consulta.v2 import blocks as B
from app.agents.consulta.v2 import guards as G
from app.agents.consulta.v2 import rules as R
from app.analysis.analyzer import BACKLOG_LABEL, is_small_accounts
from app.analysis.contracts import DATA_INTENTS, AggregateRequest, Condition, Perimeter, Plan
from app.analysis.data_access import DataAccess, DataError
from app.analysis.requester import CLIENT_DIM, bridge_columns, request_for

_SWAP = re.compile(
    r"^\s*¿?\s*(?:y|e|pero|ahora)\s+(?:en\s+|para\s+|con\s+|de\s+|del\s+|a\s+)?(?:el\s+|la\s+|los\s+|las\s+)?"
    r"(?:bloque\s+|responsable\s+|portfolio\s+)?(?P<x>[^?¿]{1,40}?)\s*[?.!]*\s*$",
    re.I,
)
_CLIENTS_SUBJECT = re.compile(
    r"^\s*¿?\s*(?:y\s+)?(?:(?:qu[eé]|cu[aá]les|qui[eé]nes)\s+clientes?\s+(?:lo|la|los|las|esto|eso|ello)\s+\w+"
    r"|qu[eé]\s+clientes?\s+hay\s+detr[aá]s)\b",
    re.I,
)
_SMALL_ACCOUNTS = re.compile(
    r"^\s*¿?\s*(?:y\s+)?(?:(?:qu[ií]ta|quita|quitar|excluy|exclu[ií]|elimin|saca|descart|resta)\w*\s+(?:me\s+)?|sin\s+(?:contar\s+|incluir\s+|considerar\s+|tener\s+en\s+cuenta\s+)?)(?:todas\s+)?(?:las?\s+)?"
    r"(?:peque[ñn]as?\s+cuentas?|small\s+accounts?|sub-?cg\s*0|cartera\s+sin\s+cliente|cuentas\s+sin\s+cliente)\s*[?.!]*\s*$",
    re.I,
)
_CLIENTS = re.compile(
    r"^\s*¿?\s*(?:y\s+)?(?:(?:qu[eé]|cu[aá]les|qui[eé]nes)\s+clientes?\s+(?:lo|la|los|las|esto|eso|ello)\s+\w+"
    r"|por\s+clientes?"
    r"|(?:desglosa|desgl[oó]salo|b[aá]jalo|desglosalo)\s+por\s+clientes?"
    r"|qu[eé]\s+clientes?\s+hay\s+detr[aá]s)\b",
    re.I,
)
_REGROUP = re.compile(
    r"^\s*¿?\s*(?:(?:y|e|pero|ahora)\s+)?(?:(?:desgl[oó]sa|b[aá]ja|ag[rú]pa|mu[eé]stra|ve)(?:lo|la|los|las)?\s+)?"
    r"(?:(?:y\s+)?(?:por|a\s+nivel\s+de|seg[uú]n)\s+[^?¿]{1,40}?)\s*[?.!]*\s*$",
    re.I,
)
_LFY_WORD = r"(?:a[ñn]o\s+(?:pasado|anterior)|lfy|\bpy\b|prior\s+year)"
_LFY_FU = re.compile(
    rf"^\s*¿?\s*(?:(?:y|e|pero|ahora)\s+(?:en\s+|con\s+|contra\s+|frente\s+al?\s+|vs\.?\s+|respecto\s+(?:a|al)\s+|comparad\w+\s+con\s+)?"
    rf"|(?:comp[aá]ra(?:lo|la|los|las)?|comparad[oa]s?)\s+(?:con|vs\.?|frente\s+al?)\s+)(?:el\s+|al\s+|del\s+)?{_LFY_WORD}\s*[?.!]*\s*$",
    re.I,
)
_WHY = re.compile(
    r"^\s*¿?\s*(?:y\s+)?(?:por\s*qu[eé]\b|a\s+qu[eé]\s+(?:se\s+debe|es\s+debid[oa])|qu[eé]\s+(?:lo|la|esto|eso)\s+(?:explica|causa|provoca|motiva)|cu[aá]l\s+es\s+la\s+causa)",
    re.I,
)
_WORST = re.compile(
    r"\b(?:el|la|los|las)\s+(?:peor(?:es)?|m[aá]s\s+(?:flojo|débil|debil|bajo))\b|\bque\s+peor\b", re.I
)
_BEST = re.compile(r"\b(?:el|la|los|las)\s+(?:mejor(?:es)?|m[aá]s\s+fuerte)\b", re.I)
_FIRST = re.compile(r"\b(?:el|la)\s+(?:primer[oa]|l[ií]der|mayor|que\s+lidera|que\s+m[aá]s)\b", re.I)
_METRIC_FU = re.compile(
    r"^\s*¿?\s*(?:y|e|pero|ahora)\s+(?:el\s+|la\s+|los\s+|las\s+|en\s+|de\s+|con\s+)?(?P<x>[^?¿]{1,40}?)\s*[?.!]*\s*$",
    re.I,
)
_OF_THOSE = re.compile(
    r"\b(?:de|entre)\s+(?:esos|esas|ellos|ellas|los\s+anteriores|las\s+anteriores)\b", re.I
)
_ORDER_THEM = re.compile(
    r"\bord[eé]na(?:los|las|lo|la|me\s+(?:los|las))?\b|\bclasif[ií]ca(?:los|las)\b|\br[aá]nkea(?:los|las)\b|\bponlos\s+en\s+orden\b",
    re.I,
)
_UP_WORDS = re.compile(
    r"\bmayor(?:es)?\b|\bm[aá]s\s+(?:alto|grande)s?\b|\bmejor(?:es)?\b|\btop\b|\bm[aá]ximo\b", re.I
)
_DOWN_WORDS = re.compile(
    r"\bmenor(?:es)?\b|\bpeor(?:es)?\b|\bm[aá]s\s+(?:bajo|peque[ñn]o|flojo)s?\b|\bm[ií]nimo\b|\bmenos\b", re.I
)
Recover = Callable[[str, Sequence[Any]], Plan | None]


def is_follow_up_question(question: str) -> bool:
    """The question is shaped like a follow-up («¿y por cliente?», «quítame las pequeñas cuentas», «¿y JMP?»)."""
    q = question or ""
    return R.is_months_follow_up(q) or any(
        rx.match(q) for rx in (_SMALL_ACCOUNTS, _CLIENTS, _REGROUP, _LFY_FU, _WHY, _SWAP, _METRIC_FU)
    )


BARE_FOLLOW_UP = (
    "Esa pregunta continúa una respuesta anterior y esta conversación no tiene ninguna. ¿De qué métrica y perímetro quieres "
    "el dato? Por ejemplo: «Revenue de LS frente al año pasado» o «margen de Top Client»."
)


def is_bare_follow_up(question: str) -> bool:
    """«¿Y el año pasado?», «¿y por cliente?», «¿y el margen?», «sin las pequeñas cuentas», «¿en meses?» as the FIRST turn: they
    refer to an answer that does not exist (qset S267, S259), so they are asked about, never answered as another period."""
    q = question or ""
    if any(rx.match(q) for rx in (_LFY_FU, _CLIENTS, _SMALL_ACCOUNTS, _ORDINAL_FU)) or R.is_months_follow_up(
        q
    ):
        return True
    m = _METRIC_FU.match(q)
    if not m or not G.metrics_in_question(m.group("x")) or _perimeter_of(m.group("x")):
        return False
    x = m.group("x")
    for a, b, _ in sorted(G._metric_hits(x), reverse=True):
        x = x[:a] + " " + x[b:]  # what is left once the metric words are removed must be function words only
    return all(
        fold(w) in {"el", "la", "los", "las", "de", "del", "en", "con", "terminos", "total", "mes"}
        for w in re.findall(r"\w+", x)
    )


def prev_plan_of(history: Sequence[Any] | None) -> Plan | None:
    """The plan persisted with the previous turn, when the caller has it (tuple `(q, a, plan)` or a dict)."""
    if not history:
        return None
    last = history[-1]
    raw = (last[2] if len(last) > 2 else None) if not isinstance(last, dict) else last.get("plan")
    try:
        return Plan.model_validate(raw) if raw else None
    except ValueError:
        return None


def _perimeter_of(x: str) -> dict[str, Any] | None:
    """What the follow-up word names: {"block": code} or {"filters": {"Sub-CG": value}}; None if neither."""
    b = B.parse_block(x)
    if b:
        return {"block": b}
    hit = load_semantic_layer().industry_word_map().get(fold(x))
    return {"filters": {"Sub-CG": hit}} if hit else None


def _prev(history: Sequence[Any], recover: Recover) -> Plan | None:
    if not history:
        return None
    last = history[-1]
    q = last[0] if not isinstance(last, dict) else last.get("question", "")
    raw = (last[2] if len(last) > 2 else None) if not isinstance(last, dict) else last.get("plan")
    if raw:
        try:
            return Plan.model_validate(raw)
        except ValueError:
            pass
    return recover(str(q), history[:-1])


def _validated(plan: Plan, question: str, data: DataAccess) -> Plan | None:
    from app.agents.consulta.v2.planner import PlanError, validate_plan

    try:
        return validate_plan(plan.model_dump(), question, data, carried=plan.perimeter.filters)
    except PlanError:
        return None


def _swap(question: str, prev: Plan, data: DataAccess) -> Plan | None:
    m = _SWAP.match(question)
    new = _perimeter_of(m.group("x")) if m else None
    if new is None or prev.intent not in DATA_INTENTS:
        return None
    per = Perimeter(block=new.get("block"), filters=new.get("filters", {}))
    plan = prev.model_copy(update={"perimeter": per, "follow_up_of": prev.follow_up_of or "previa"})
    return _validated(plan, question, data)


_ENTITY_DIMS = ("Sub-Ind", "Master Client Level 1 Name")


def _sibling_swap(question: str, prev: Plan, data: DataAccess) -> Plan | None:
    """«¿y ELE?» after «¿y solo Accenture Edge?» (Segment MM-PRD): the word is another value of a dimension the previous
    perimeter already filters, so only that value changes and every other filter stays. Left to the planner this
    sometimes dropped Segment MM-PRD and answered the whole ELE (bank MM-18, R6: 12.937,33 k$ instead of 5.902,00 k$)."""
    m = _SWAP.match(question)
    values_of = getattr(data, "dimension_values", None)
    if not m or values_of is None or prev.intent not in DATA_INTENTS or not prev.perimeter.filters:
        return None
    x = fold(m.group("x"))
    for dim, cur in prev.perimeter.filters.items():
        current = {fold(str(v)) for v in (cur if isinstance(cur, list) else [cur])}
        if x in current:
            return None  # the same value again: not a swap
        try:
            hit = next((v for v in values_of(dim, limit=100_000) if fold(str(v)) == x), None)
        except (KeyError, DataError):
            continue
        if hit is not None:
            filters = {**prev.perimeter.filters, dim: hit}
            if dim in _ENTITY_DIMS:  # «Ferrovial» is Sub-Ind AND client: «¿y Inditex?» replaces both, never one of them
                for other in [k for k in filters if k != dim and k in _ENTITY_DIMS]:
                    del filters[other]
            per = prev.perimeter.model_copy(update={"filters": filters})
            plan = prev.model_copy(update={"perimeter": per, "follow_up_of": prev.follow_up_of or "previa"})
            return _validated(plan, question, data)
    return None


def _subject(prev: Plan, data: DataAccess) -> tuple[str, str] | None:
    """(dimension, raw label) of the worst non-small group of the previous ranking / comparison."""
    req = request_for(prev)
    if req is None or not req.group_by or req.group_by[0] == CLIENT_DIM:
        return None
    res = data.aggregate(req)
    dim = req.group_by[0]
    for r in res.rows:
        lab = r.group.get(dim)
        if lab is not None and not is_small_accounts(lab):
            return dim, lab
    return None


def _deviation_metric(metrics: list[str]) -> str | None:
    return next((m for m in metrics if "B/(W)" in m), None)


def _drill_metric(prev: Plan) -> str | None:
    """The metric a «por cliente» follow-up keeps: the deviation vs plan / LFY when the previous answer showed one,
    else its first (level) metric. None when the previous answer carried no metric to keep."""
    if prev.intent == "puente_desviacion":
        cols = bridge_columns((prev.metrics or ["Revenue"])[0])
        return cols[3] if cols else None
    if prev.intent == "causas":
        return _dev_metric(prev)
    if not prev.metrics:
        return None
    return _deviation_metric(prev.metrics) or next((m for m in prev.metrics if not m.endswith(" Plan")), None)


_ASC_WORDS = re.compile(r"\b(?:menor(?:es)?|menos|peor(?:es)?|m[aá]s\s+bajo|m[ií]nimo)\b", re.I)


def _drill_order(question: str, metric: str, prev: Plan) -> str:
    """Natural order of a ranking by client: «más / mayor» (levels such as Revenue, Missing Rev, backlog) descending;
    deviations vs plan / LFY worst first (ascending); «menos / peor» ascending. The previous order is never
    inherited blindly (an ascending order made a Missing Rev ranking list five zeros, CT-25)."""
    if _ASC_WORDS.search(question):
        return "asc"
    if "B/(W)" in metric or "GILC" in metric:
        return prev.order if prev.order in ("asc", "abs") and R.is_lfy_metric(metric) else "asc"
    return "desc"


def _drill(question: str, prev: Plan, data: DataAccess) -> Plan | None:
    if prev.intent not in (
        "ranking_desviacion",
        "comparacion",
        "puente_desviacion",
        "valor",
        "composicion",
        "detalle",
        "causas",
    ):
        return None
    if prev.derive or _prev_dim(prev) == CLIENT_DIM:
        return None
    metric = _drill_metric(prev)
    if metric is None:
        return None
    filters = dict(prev.perimeter.filters)
    if _CLIENTS_SUBJECT.match(question) and prev.intent in (
        "ranking_desviacion",
        "comparacion",
        "composicion",
    ):
        try:  # «¿qué clientes lo explican?»: the singular referent = the worst group of the previous answer
            sub = _subject(prev, data)
        except DataError:
            return None
        if sub is None:
            return None
        dim, lab = sub
        for k in [k for k in filters if _same_dim(k, dim)]:
            del filters[k]
        filters[dim] = lab
    order = _drill_order(question, metric, prev)
    upd: dict[str, Any] = {
        "intent": "ranking_desviacion", "metrics": [metric], "group_by": [CLIENT_DIM], "n": 5, "order": order,
        "condition": None, "derive": None, "period": None,
    }  # fmt: skip
    if R.is_lfy_metric(metric) and "CCI%" not in metric:
        upd["metrics"] = [metric, "Sales GILC%" if metric.startswith("Sales") else "Rev GILC%"]
    plan = prev.model_copy(
        update={
            **upd,
            "perimeter": Perimeter(block=prev.perimeter.block, filters=filters),
            "follow_up_of": "previa",
        }
    )
    return _validated_lfy(plan, data) if R.is_lfy_metric(metric) else _validated(plan, question, data)


def small_accounts_keeps_metric(prev: Plan) -> bool:
    """«sin pequeñas cuentas» after a RATE (GILC%, CCI%, B2B) or a vs-LFY answer keeps that metric over the perimeter without
    the bucket; after a level or a plan gap it is the bridge (small accounts + performance)."""
    return bool(
        prev.metrics
        and (
            any(R.is_lfy_metric(m) for m in prev.metrics) or R.plan_families(prev.metrics) & {"margin", "b2b"}
        )
        and prev.intent in ("valor", "comparacion", "ranking_desviacion", "composicion", "detalle")
    )


def _small_accounts(question: str, prev: Plan, data: DataAccess) -> Plan | None:
    """«quítame las pequeñas cuentas»: the bridge of the SAME perimeter (gap = small accounts + performance). The
    engine's performance figure is the gap without them; a perimeter with none says so (MM-PRD has no Sub-CG 0)."""
    if prev.intent in ("sin_fuente", "fuera_de_alcance", "alertas", "calidad", "definicion", "acciones"):
        return None
    if prev.intent in ("ranking_desviacion", "comparacion", "detalle") and CLIENT_DIM in (
        prev.group_by or []
    ):
        # a ranking of CLIENTS already leaves the small-accounts bucket («Not Assigned») out: «¿y sin contar pequeñas
        # cuentas?» gets the same ranking, and the pipeline says so (qset M29.T3), not a bridge of another shape
        return prev.model_copy(
            update={"follow_up_of": "previa"}
        )  # already valid: no re-validation (it would exclude Sub-CG 0 again)
    fam = R.plan_families(prev.metrics)
    if small_accounts_keeps_metric(prev):
        # the previous answer was a RATE (GILC%, CCI%, B2B) or a vs-LFY figure: the bridge is the gap vs plan, another metric;
        # the same metric(s) over the perimeter without the bucket is what was asked (qset M37.T3: «¿y sin pequeñas cuentas?»
        # after the Sales GILC% answered with the Sales gap)
        suffix = " frente al año pasado" if any(R.is_lfy_metric(m) for m in prev.metrics) else ""
        plan = prev.model_copy(update={"follow_up_of": "previa"})
        from app.agents.consulta.v2.planner import PlanError, validate_plan

        try:
            return validate_plan(
                plan.model_dump(),
                question.rstrip("?! ") + suffix,
                data,
                lfy_trusted=bool(suffix),
                carried=plan.perimeter.filters,
            )
        except PlanError:
            return None
    base = "Sales" if fam == {"sales"} else "Revenue"
    plan = Plan(
        intent="puente_desviacion", metrics=[base],
        perimeter=Perimeter(block=prev.perimeter.block, filters=dict(prev.perimeter.filters)),
        follow_up_of="previa",
    )  # fmt: skip
    return _validated(plan, question, data)


def _same_dim(a: str, b: str) -> bool:
    try:
        return C.resolve_dimension(a) == C.resolve_dimension(b)
    except C.ToolError:
        return False


def _dev_metric(prev: Plan) -> str:
    fam = R.plan_families(prev.metrics)
    return (
        "Sales B/(W) Plan"
        if fam == {"sales"}
        else "CCI% B/(W) Plan"
        if fam == {"margin"}
        else "Revenue B/(W) Plan"
    )


def _prev_dim(prev: Plan) -> str | None:
    req = request_for(prev) if prev.intent in DATA_INTENTS else None
    return req.group_by[0] if req is not None and req.group_by and prev.intent != "causas" else None


def _referent(question: str, prev: Plan, data: DataAccess) -> dict[str, Any]:
    """The group «el peor / el mejor / el primero» (or, without a word, the leader of the previous answer) refers to:
    {dimension: raw label} to merge into the perimeter, or {} when the previous answer had no groups (its whole
    perimeter is the subject). Worst / best = deviation vs plan of the previous perimeter, small accounts excluded."""
    dim = _prev_dim(prev)
    if dim is None or dim == CLIENT_DIM and prev.intent == "valor":
        return {}
    worst, best = bool(_WORST.search(question)), bool(_BEST.search(question))
    if not (worst or best):
        sub = _subject(prev, data)
        return {sub[0]: sub[1]} if sub else {}
    bw = _dev_metric(prev)
    req = AggregateRequest(metrics=[bw], filters=prev.perimeter.filters, group_by=[dim], order_by=bw,
                           order="asc" if worst else "desc")  # fmt: skip
    for r in data.aggregate(req).rows:
        lab = r.group.get(dim)
        if lab is not None and not is_small_accounts(lab) and r.values.get(bw) is not None:
            return {dim: lab}
    return {}


def _merge_filters(prev: Plan, ref: dict[str, Any]) -> dict[str, Any]:
    filters = dict(prev.perimeter.filters)
    for dim, lab in ref.items():
        for k in [k for k in filters if _same_dim(k, dim)]:
            del filters[k]
        filters[dim] = lab
    return filters


def _words_order(question: str, metric: str | None) -> str | None:
    """«de peor a mejor» / «de menor a mayor» = ascending; «de mejor a peor» / «de mayor a menor» = descending."""
    q = fold(question)
    m = re.search(r"de\s+(peor|menor|mas\s+bajo|menos)\s+a\s+(mejor|mayor|mas\s+alto|mas)", q)
    if m:
        return "asc"
    m = re.search(r"de\s+(mejor|mayor|mas\s+alto|mas)\s+a\s+(peor|menor|mas\s+bajo|menos)", q)
    if m:
        return "desc"
    if _DOWN_WORDS.search(question) and not _UP_WORDS.search(question):
        return "asc"
    if _UP_WORDS.search(question) and not _DOWN_WORDS.search(question):
        return "desc"
    return None


def _of_those(question: str, history: Sequence[Any], data: DataAccess) -> Plan | None:
    """«¿cuáles son los 3 mayores de esos?» after a threshold / ranking answer: the SAME set (condition and perimeter of
    the previous plan) ranked again, top N in the order asked (qset M13.T2: the answer repeated the previous ranking)."""
    if not _OF_THOSE.search(question):
        return None
    prev = prev_plan_of(history)
    if prev is None or prev.intent != "ranking_desviacion" or not prev.group_by:
        return None
    order = _words_order(question, None)
    n = R.count_in(question)
    if order is None or n is None:
        return None
    if prev.condition is None and (prev.n is None or n > prev.n or order != (prev.order or "desc")):
        return None  # a plain top-N cannot be re-ranked from its rows: the planner handles it
    plan = prev.model_copy(update={"n": n, "order": order, "follow_up_of": "previa"})
    return _validated(plan, question, data)


_SIGN_FU = re.compile(
    r"^\s*¿?\s*(?:y\s+)?(?:(?:solo|s[oó]lo|only|just|únicamente|unicamente)\s+)?(?:(?:los|las|the)\s+)?(?:(?:que\s+)?(?:van|est[aá]n|quedan|are)\s+)?"
    r"(?:(?P<neg>negativ[oa]s|negatives|en\s+rojo|que\s+(?:bajan|caen|restan)|por\s+debajo(?:\s+del\s+plan)?|below(?:\s+plan)?)"
    r"|(?P<pos>positiv[oa]s|positives|en\s+verde|que\s+(?:suben|crecen|suman)|por\s+encima(?:\s+del\s+plan)?|above(?:\s+plan)?))"
    r"\s*[?.!]*\s*$",
    re.I,
)
_LISTINGS = ("comparacion", "ranking_desviacion", "composicion", "detalle")


def _sign_filter(question: str, history: Sequence[Any], data: DataAccess) -> Plan | None:
    """«only the negatives» / «solo los que van por encima» after a listing: the same listing kept to the rows on that
    side of zero, as an engine condition (every row named), not a re-order (qset2 C19: the planner sorted ascending and
    still listed CGS +2.854,14 k$)."""
    m = _SIGN_FU.match(question or "")
    prev = prev_plan_of(history) if m else None
    if prev is None or prev.intent not in _LISTINGS or not prev.group_by or not prev.metrics:
        return None
    metric = _deviation_metric(prev.metrics) or prev.metrics[0]
    neg = bool(m.group("neg"))  # type: ignore[union-attr]
    plan = prev.model_copy(
        update={
            "intent": "ranking_desviacion",
            "metrics": [metric],
            "condition": Condition(metric=metric, op="<" if neg else ">", value=0.0),
            "order": "asc" if neg else "desc",
            "n": None,
            "follow_up_of": "previa",
        }
    )
    return _validated(plan, question, data)


def _order_them(question: str, history: Sequence[Any], data: DataAccess) -> Plan | None:
    """«ordénalos de peor a mejor» after several single-entity answers (Puig, Acciona, Sonae): those entities side by
    side in one ranked comparison of the metric they showed (qset M33.T4: the answer ranked the whole close)."""
    if not _ORDER_THEM.search(question) or not history:
        return None
    entities: list[str] = []
    dim: str | None = None
    metrics: list[str] = []
    for item in reversed(list(history)[-6:]):
        p = prev_plan_of([item])
        if p is None or p.intent != "valor" or len(p.perimeter.filters) != 1 or p.perimeter.block:
            break
        ((k, v),) = p.perimeter.filters.items()
        d = C.resolve_dimension(k)
        if isinstance(v, list) or (dim and d != dim):
            break
        dim, metrics = d, metrics or p.metrics
        if v not in entities:
            entities.append(v)
    if len(entities) < 2 or dim is None:
        return None
    metric = _deviation_metric(metrics) or next((m for m in metrics if not m.endswith(" Plan")), None)
    if metric is None:
        return None
    order = _words_order(question, metric) or ("asc" if "B/(W)" in metric else "desc")
    plan = Plan(
        intent="comparacion", metrics=[metric], group_by=[dim], order=order, follow_up_of="previa",
        perimeter=Perimeter(filters={dim: list(reversed(entities))}),
    )  # fmt: skip
    return _validated(plan, question, data)


def _validated_lfy(plan: Plan, data: DataAccess) -> Plan | None:
    from app.agents.consulta.v2.planner import PlanError, validate_plan

    try:
        return validate_plan(
            plan.model_dump(), "frente al año pasado", data, lfy_trusted=True, carried=plan.perimeter.filters
        )
    except PlanError:
        return None


def _lfy(prev: Plan, data: DataAccess) -> Plan | None:
    """«¿y el año pasado?» after any answer: keep perimeter + subject, switch the comparison to vs LFY."""
    if prev.intent in ("sin_fuente", "fuera_de_alcance", "alertas", "calidad", "definicion", "acciones"):
        return None
    dim = _prev_dim(prev)
    margin = R.plan_families(prev.metrics) == {"margin"}
    base, gilc = R.lfy_metrics("", prev.metrics)
    if prev.versus:  # the same two perimeters, now against last year (qset M20.T4)
        pair = prev.model_copy(
            update={
                "metrics": ["CCI% B/(W) LFY"] if margin else [f"{base} B/(W) LFY", gilc],
                "follow_up_of": "previa",
            }
        )
        return _validated_lfy(pair, data)
    per = Perimeter(block=prev.perimeter.block, filters=dict(prev.perimeter.filters))
    if dim and prev.intent in ("ranking_desviacion", "comparacion"):
        order = prev.order if prev.order in ("asc", "desc") else "abs"
        if prev.intent == "ranking_desviacion" and not prev.order:
            order = "asc"
        metrics = ["CCI% B/(W) LFY"] if margin else [f"{base} B/(W) LFY", gilc]
        upd: dict[str, Any] = {"intent": prev.intent, "metrics": metrics, "group_by": [dim], "order": order,
                               "condition": None, "derive": None}  # fmt: skip
    else:
        metrics = (
            ["CCI%", "CCI% LFY", "CCI% B/(W) LFY"]
            if margin
            else [f"{base} Restated", f"{base} Prior Year", f"{base} B/(W) LFY", gilc]
        )
        upd = {"intent": "valor", "metrics": metrics, "group_by": None, "order": None, "n": None,
               "condition": None, "derive": None}  # fmt: skip
    plan = prev.model_copy(update={**upd, "perimeter": per, "follow_up_of": "previa", "period": None})
    return _validated_lfy(plan, data)


_ORDINALS = {
    "primer": 1,
    "segund": 2,
    "tercer": 3,
    "cuart": 4,
    "quint": 5,
    "sext": 6,
    "septim": 7,
    "octav": 8,
    "noven": 9,
    "decim": 10,
}
_ORDINAL_FU = re.compile(
    r"^\s*¿?\s*(?:y\s+)?(?:(?:cu[aá]l|qu[eé]|qui[eé]n)\s+(?:es\s+)?)?(?:el|la|los|las)?\s*"
    r"(?P<o>primer|segund|tercer|cuart|quint|sext|s[eé]ptim|octav|noven|d[eé]cim)(?:o|a|os|as)?\s*(?:de\s+(?:la\s+)?(?:lista|ranking|top))?\s*[?.!]*\s*$"
    r"|^\s*¿?\s*(?:y\s+)?(?:el|la)\s+(?P<last>[uú]ltim[oa])\s*[?.!]*\s*$",
    re.I,
)


# «el tercero, cuánto backlog tiene?»: the bare pick plus the metric it asks about (R6, qset2 C10#1: the LLM planner took
# the 4th row of the list as «el tercero»; the position is the list's, never the planner's)
_ORDINAL_METRIC = re.compile(
    r"^\s*¿?\s*(?:y\s+)?(?:el|la)\s+(?P<o>primer|segund|tercer|cuart|quint|sext|s[eé]ptim|octav|noven|d[eé]cim)(?:o|a)\b[\s,:;-]*(?P<rest>[^?¿]{3,80}?)\s*[?.!]*\s*$",
    re.I,
)


def _ordinal_metric(question: str) -> tuple[re.Match[str], str] | None:
    m = _ORDINAL_METRIC.match(question or "")
    if m is None or not (named := G.metrics_in_question(m.group("rest"))):
        return None
    return m, named[0]


def _ordinal(question: str, prev: Plan, data: DataAccess) -> Plan | None:
    """«¿y el segundo?» after a ranking: THAT group alone (its value), never the top-N again (qset M03.T2: the answer
    repeated the top 2 and the next «ese cliente» took the first)."""
    m = _ORDINAL_FU.match(question)
    asked: str | None = None
    if m is None and (om := _ordinal_metric(question)) is not None:
        m, asked = om
    if (
        m is None
        or prev.intent not in ("ranking_desviacion", "comparacion", "composicion", "detalle")
        or not prev.metrics
    ):
        return None
    req = request_for(prev)
    if req is None or not req.group_by:
        return None
    try:
        rows = [
            r
            for r in data.aggregate(req.model_copy(update={"limit": None})).rows
            if not is_small_accounts(r.group.get(req.group_by[0]))
        ]
    except DataError:
        return None
    if m.groupdict().get("last"):
        idx = (prev.n or len(rows)) - 1 if prev.n else len(rows) - 1
    else:
        idx = _ORDINALS[fold(m.group("o"))] - 1
    if idx < 0 or idx >= len(rows) or (prev.n and idx >= prev.n):
        return None
    dim, lab = req.group_by[0], rows[idx].group[req.group_by[0]]
    filters = _merge_filters(prev, {dim: lab})
    metric = asked or prev.metrics[0]
    plan = prev.model_copy(
        update={
            "intent": "valor", "metrics": [metric], "group_by": None, "n": None, "order": None, "condition": None,
            "derive": None, "perimeter": Perimeter(block=prev.perimeter.block, filters=filters), "follow_up_of": "previa",
        }
    )  # fmt: skip
    return _validated_lfy(plan, data) if R.is_lfy_metric(metric) else _validated(plan, question, data)


def _months(question: str, prev: Plan, data: DataAccess) -> Plan | None:
    """«¿en meses?» / «¿cuántos meses son?» after a backlog answer: the months of THAT backlog (Total, Current FY, a
    quarter...) over the Revenue of the month, same perimeter or pair of perimeters (qset M09.T3, M19.T3, M36.T3)."""
    if prev.intent not in ("valor", "comparacion") or prev.group_by:
        return None
    shown = [m for m in prev.metrics if m in BACKLOG_LABEL]
    if not shown:
        return None
    metrics = [*shown[:1], "Revenue"]
    plan = prev.model_copy(
        update={
            "intent": "comparacion" if prev.versus else "valor", "metrics": metrics, "derive": "backlog_meses",
            "order": prev.order if prev.versus else None, "n": None, "condition": None, "group_by": None,
            "follow_up_of": "previa",
        }
    )  # fmt: skip
    return _validated(plan, question, data)


_COMPARE_WITH = re.compile(
    r"^\s*¿?\s*(?:y\s+)?(?:comp[aá]ra(?:lo|la|los|las)?|comp[aá]rame(?:lo|la)?|comparad[oa]s?)\s+(?:con|contra|vs\.?|frente\s+a)\s+(?:el\s+|la\s+|los\s+|las\s+)?(?P<x>[^?¿]{1,40}?)\s*[?.!]*\s*$",
    re.I,
)


def _compare_with(question: str, prev: Plan, data: DataAccess) -> Plan | None:
    """«compáralo con MedTech» after an answer about one perimeter: that perimeter and the one named, side by side, with
    the metrics (and the derived figure, months of backlog) of the previous answer (qset M36.T4)."""
    from app.agents.consulta.v2 import pairs

    m = _COMPARE_WITH.match(question)
    if m is None or prev.intent not in ("valor", "comparacion") or prev.group_by or not prev.metrics:
        return None
    if re.search(_LFY_WORD, m.group("x"), re.I):
        return None
    first = (
        Perimeter(block=prev.perimeter.block, filters=dict(prev.perimeter.filters))
        if not prev.versus
        else None
    )
    if first is None or not (first.block or first.filters):
        return None
    try:
        named = pairs._mentions(m.group("x"), data)
    except (DataError, C.ToolError):
        return None
    if len(named) != 1 or named[0].perimeter == first:
        return None
    metrics = list(prev.metrics)
    dev = next((x for x in metrics if "B/(W)" in x), None)
    if dev is not None and not prev.derive:  # a plan comparison: who is ahead is the % / gap vs plan, never the level
        base = dev.split(" B/(W)")[0]
        metrics = [f"{base} vs Plan %", dev] if base in ("Revenue", "Sales") else [dev]
    plan = Plan(
        intent="comparacion", metrics=metrics, versus=[first, named[0].perimeter], derive=prev.derive,
        order="desc", follow_up_of="previa",
    )  # fmt: skip
    return _validated(plan, question, data)


def _regroup(question: str, prev: Plan, data: DataAccess) -> Plan | None:
    """«¿y por Sub-CG?»: same metric(s), comparison, order and perimeter; only the dimension changes."""
    dim = G.infer_group_by(question)
    if dim is None or prev.derive or prev.intent not in (
        "comparacion", "ranking_desviacion", "composicion", "detalle", "valor", "puente_desviacion"
    ):  # fmt: skip
        return None
    upd: dict[str, Any] = {"group_by": [dim], "follow_up_of": prev.follow_up_of or "previa"}
    if prev.intent == "valor":
        if not prev.metrics:
            return None
        intent = G.group_intent(prev.metrics)
        upd.update(intent=intent, metrics=prev.metrics if intent == "detalle" else prev.metrics[:1])
    plan = prev.model_copy(update=upd)
    out = (
        _validated_lfy(plan, data)
        if any(R.is_lfy_metric(m) for m in plan.metrics)
        else _validated(plan, question, data)
    )
    if out is not None and prev.order == "abs" and out.order != "abs":
        out = out.model_copy(
            update={"order": "abs"}
        )  # the normaliser resets «abs» when the words are not in the question
    return out


def _why(question: str, prev: Plan, data: DataAccess) -> Plan | None:
    """«¿por qué?» / «¿por qué se desvía el peor?»: the driver decomposition of the referent."""
    if prev.intent in ("sin_fuente", "fuera_de_alcance", "definicion", "calidad", "acciones"):
        return None
    if re.search(r"difier", question, re.I) and any("Operations" in m for m in prev.metrics):
        base = (
            "Sales" if R.plan_families(prev.metrics) == {"sales"} else "Revenue"
        )  # «¿por qué difieren?» = the two variants
        both = Plan(intent="valor", metrics=[f"{base} B/(W) Plan", f"{base} B/(W) Plan Operations"],
                    perimeter=Perimeter(block=prev.perimeter.block, filters=dict(prev.perimeter.filters)), follow_up_of="previa")  # fmt: skip
        return _validated(both, question, data)
    try:
        ref = _referent(question, prev, data)
    except DataError:
        return None
    base = "Sales" if R.plan_families(prev.metrics) == {"sales"} else "Revenue"
    per = Perimeter(block=prev.perimeter.block, filters=_merge_filters(prev, ref))
    plan = Plan(intent="causas", metrics=[base], perimeter=per, follow_up_of="previa")
    return _validated(plan, question, data)


def _metric_swap(question: str, prev: Plan, data: DataAccess) -> Plan | None:
    """«¿y el B2B?»: same perimeter AND subject (the referent of the previous answer), another metric."""
    m = _METRIC_FU.match(question)
    named = G.metrics_in_question(m.group("x")) if m else []
    if not named or prev.intent in ("sin_fuente", "fuera_de_alcance", "alertas", "calidad", "acciones"):
        return None
    new = named[0]
    x = m.group("x") if m else ""
    if (
        new == "Contract CI"
        and re.search(r"\bmargen\b|\bcci\b", x, re.I)
        and not re.search(r"contract\s+ci|\bcoci\b|k\$", x, re.I)
    ):
        new = "CCI%"  # «¿y en términos de margen?» is the margin RATE (CCI%), not the Contract CI amount
    plan_ctx = any("B/(W)" in mm or mm.endswith(" Plan") for mm in prev.metrics) or prev.intent in (
        "puente_desviacion",
        "causas",
    )
    dim = (
        _prev_dim(prev)
        if prev.intent in ("ranking_desviacion", "comparacion", "composicion", "detalle")
        else None
    )
    if prev.intent == "puente_desviacion" and new in ("Revenue", "Sales"):
        # «sin pequeñas cuentas» then «¿y en Sales?»: the same bridge (small accounts + performance) of the other metric
        bridge = Plan(intent="puente_desviacion", metrics=[new], perimeter=Perimeter(block=prev.perimeter.block,
                      filters=dict(prev.perimeter.filters)), follow_up_of="previa")  # fmt: skip
        return _validated(bridge, question, data)
    if new in ("Revenue", "Sales") and plan_ctx:
        metrics = [f"{new} B/(W) Plan"]
    elif new == "CCI%" and plan_ctx:
        metrics = ["CCI% B/(W) Plan"] if dim else ["CCI%", "CCI% Plan", "CCI% B/(W) Plan"]
    elif new == "B2B":
        metrics = ["B2B", "Sales", "Revenue"]
    else:
        metrics = [new]
    per = Perimeter(block=prev.perimeter.block, filters=dict(prev.perimeter.filters))
    if dim and prev.intent == "ranking_desviacion" and len(metrics) == 1:
        upd: dict[str, Any] = {"intent": "ranking_desviacion", "metrics": metrics, "group_by": [dim], "n": prev.n,
                               "order": "asc" if "B/(W)" in metrics[0] else _drill_order(question, metrics[0], prev)}  # fmt: skip
    elif dim and len(metrics) == 1 or dim and new == "B2B":
        upd = {"intent": "comparacion", "metrics": metrics[:1], "group_by": [dim], "order": None, "n": None}
    else:
        upd = {"intent": "valor", "metrics": metrics, "group_by": None, "order": None, "n": None}
    plan = prev.model_copy(update={**upd, "perimeter": per, "condition": None, "derive": None,
                                   "follow_up_of": "previa"})  # fmt: skip
    return _validated(plan, question, data)


def _industry_in(question: str, min_len: int = 3) -> dict[str, Any]:
    """An industry word named in the question («el bloque de Life Sciences») as a Sub-CG perimeter filter: the whole
    `acciones` package (alerts, Missing Rev, clients, small accounts) is scoped to it (ISSUE-029)."""
    q = fold(question)
    if re.search(r"\bmm\b|mid[\s-]*market|\bmm-?prd\b", q):
        return {
            "Segment": "MM-PRD"
        }  # «MM: dime en qué centrarme»: Mid Market is a Segment, never a Responsable block
    if re.search(r"\btop[\s-]*clients?\b", q):
        return {"Sub-CG": "Top Client"}
    words = load_semantic_layer().industry_word_map()
    for word in sorted(words, key=len, reverse=True):
        if len(word) >= min_len and re.search(rf"(?<![\w/]){re.escape(word)}(?![\w/])", q):
            return {"Sub-CG": words[word]}
    return {}


COUNTRY_DIM = "Country/ Location"
_COUNTRY_WORDS = {"spain": "Spain", "españa": "Spain", "espana": "Spain", "portugal": "Portugal"}


def countries_in(question: str) -> list[str]:
    """Country values the question names, in order of appearance («Spain frente a Portugal» -> [Spain, Portugal])."""
    q = fold(question)
    hits = sorted(
        (m.start(), _COUNTRY_WORDS[m.group(0)])
        for m in re.finditer(r"(?<!\w)(?:spain|españa|espana|portugal)(?!\w)", q)
    )
    return list(dict.fromkeys(v for _, v in hits))


def _countries_plan(question: str, data: DataAccess) -> Plan | None:
    """«Revenue de Spain frente a Portugal»: two countries are values of Country/ Location, never Sub-CG PORTUGAL
    plus a «no trae Spain» (CT-12). The same metric for both, side by side (a share when it is additive)."""
    from app.agents.consulta.v2.planner import PlanError, validate_plan

    countries = countries_in(question)
    if len(countries) < 2:
        return None
    from app.agents.consulta.v2 import pairs

    if len(countries) == 2 and re.search(r"\bmejor\b|\bpeor\b|\bplan\b|presupuesto|desviaci[oó]n|b/\(w\)", question, re.I):
        # «¿Portugal va mejor o peor que Spain contra plan?»: the two countries side by side against plan, who is ahead
        # (a share of Revenue is another question: the planner answered it and nobody was ahead of anything)
        sides = [Perimeter(filters={COUNTRY_DIM: c}) for c in countries]
        ms = pairs.pair_metrics(question)
        if len(ms) == 1 and ms[0] in ("Revenue B/(W) Plan", "Sales B/(W) Plan"):
            ms = [ms[0].replace("B/(W) Plan", "vs Plan %"), ms[0]]  # who is ahead = the % of plan (sizes differ 16 to 1)
        return pairs.pair_plan(question, sides, ms, data)
    metrics = G.metrics_in_question(question) or ["Revenue"]
    intent = G.group_intent(metrics)
    plan = Plan(
        intent=intent, metrics=metrics if intent == "detalle" else metrics[:1], group_by=[COUNTRY_DIM],
        perimeter=Perimeter(filters={COUNTRY_DIM: countries}),
    )  # fmt: skip
    try:
        return validate_plan(plan.model_dump(), question, data)
    except PlanError:
        return None


_ALERTS_SHORT = re.compile(
    r"^\s*¿?\s*(?:y\s+)?(?:(?:mis|las|qu[eé]|cu[aá]les|cu[aá]ntas)\s+)*alertas(?:\s+(?:hay|tengo|tiene|activas))?\s*[?.!]*\s*$",
    re.I,
)
_ACTION_FU = re.compile(
    r"^\s*¿?\s*(?:y\s+)?(?:qu[eé]|c[oó]mo)\s+(?:hago|persigo|priorizo|reviso|miro)\b[^?]{0,25}[?.!]*\s*$"
    r"|^\s*¿?\s*y\s+(?:su|sus)\s+missing\s*rev\w*\b[^?]{0,20}[?.!]*\s*$"
    r"|^\s*¿?\s*y\s+(?:su|sus|el|la|los|las)\s+(?:clientes?|tareas|acciones|pendientes)\b[^?]{0,20}[?.!]*\s*$",
    re.I,
)


def _scope_of(prev: Plan | None) -> Perimeter | None:
    """The block / filters the previous turn answered for (None when it was the whole close or a non-data turn)."""
    if prev is None or not (prev.perimeter.block or prev.perimeter.filters):
        return None
    return Perimeter(
        block=prev.perimeter.block, filters={} if prev.perimeter.block else dict(prev.perimeter.filters)
    )


def _scope_follow_up(question: str, history: Sequence[Any] | None, data: DataAccess) -> Plan | None:
    """«¿alertas?», «¿y qué hago entonces?», «¿y su Missing Rev?» after an answer about a block / Sub-CG / client: the
    same perimeter (qset M35.T2-T4: «¿alertas?» after «bloque AG: revenue» answered for the whole close)."""
    from app.agents.consulta.v2.planner import PlanError, validate_plan

    per = _scope_of(prev_plan_of(history))
    alerts, action = bool(_ALERTS_SHORT.match(question)), bool(_ACTION_FU.match(question))
    if per is None or not (alerts or action) or B.code_token_in(question) or _industry_in(question):
        return None
    plan = Plan(intent="alertas" if alerts else "acciones", perimeter=per, follow_up_of="previa")
    try:
        return validate_plan(plan.model_dump(), question, data, carried=per.filters)
    except PlanError:
        return None


def resolve_direct(
    question: str, context: dict[str, Any] | None, data: DataAccess, history: Sequence[Any] | None = None
) -> Plan | None:
    """Questions whose reading needs no LLM: action questions («¿qué debería hacer esta semana en mi cartera NS?»), a
    comparison of two countries («Revenue de Spain frente a Portugal») and «¿alertas?» / «¿y qué hago?» about the
    perimeter of the previous answer."""
    if R.is_owner_question(question):
        from app.agents.consulta.v2.planner import PlanError, validate_plan
        from app.analysis.requester import OWNERS_TOPICS

        block = B.parse_block((context or {}).get("block") or "") if (context or {}).get("block") else None
        block = block or B.block_in_question(question) or B.code_token_in(question)
        missing = bool(re.search(r"missing|perseguir|recuperar|cobrar|facturar", question, re.I))
        plan = Plan(
            intent="acciones", topic=OWNERS_TOPICS[0] if missing else OWNERS_TOPICS[1],
            perimeter=Perimeter(block=block, filters={} if block else _industry_in(question, min_len=2)),
        )  # fmt: skip
        try:
            return validate_plan(plan.model_dump(), question, data)
        except PlanError:
            return None
    if (scoped := _scope_follow_up(question, history, data)) is not None:
        return scoped
    if not R.is_action_question(question):
        from app.agents.consulta.v2 import pairs

        return (
            _countries_plan(question, data)
            or pairs.resolve_block_ranking(question, data)
            or pairs.resolve_pair(question, data)
        )
    from app.agents.consulta.v2.planner import PlanError, validate_plan

    block = B.parse_block((context or {}).get("block") or "") if (context or {}).get("block") else None
    filters = _industry_in(question)
    if R.is_committee_agenda(question) and not (block or filters or B.code_token_in(question)):
        plan = Plan(
            intent="acciones", topic="agenda_comite"
        )  # the CG Lead lens agenda (3 temas para el comité)
        try:
            return validate_plan(plan.model_dump(), question, data)
        except PlanError:
            return None
    plan = Plan(intent="acciones", perimeter=Perimeter(block=block, filters=filters))
    try:
        return validate_plan(plan.model_dump(), question, data)
    except PlanError:
        return None


_BACK = re.compile(
    r"^\s*¿?\s*(?:volviendo|volvamos|retomando|regresando|regresemos|vuelve)\s+(?:a|con)\s+(?:lo\s+de\s+antes|lo\s+anterior|el\s+tema\s+anterior|la\s+pregunta\s+anterior)"
    r"\s*[,:;.]?\s*(?P<rest>\S.*)$",
    re.I,
)
_DATA_PLANS = (
    "valor",
    "comparacion",
    "ranking_desviacion",
    "puente_desviacion",
    "composicion",
    "detalle",
    "causas",
)


def _back_to_topic(question: str, history: Sequence[Any], data: DataAccess) -> Plan | None:
    """«volviendo a lo de antes, ¿y el Sales?»: the follow-up applies to the last DATA answer (perimeter and subject), not to
    the aside in between (a definition, a «sin fuente») (qset M07.T3)."""
    m = _BACK.match(question)
    if m is None:
        return None
    rest = m.group("rest")
    prev = next(
        (
            p
            for item in reversed(list(history))
            if (p := prev_plan_of([item])) is not None and p.intent in _DATA_PLANS
        ),
        None,
    )
    if prev is None or not (
        _METRIC_FU.match(rest) and G.metrics_in_question(_METRIC_FU.match(rest).group("x"))
    ):  # type: ignore[union-attr]
        return None
    return _metric_swap(rest, prev, data)


def resolve_follow_up(
    question: str, history: Sequence[Any] | None, data: DataAccess, recover: Recover
) -> Plan | None:
    """A validated Plan for a perimeter-swap / client-drill follow-up, or None (the LLM planner decides)."""
    if not history:
        return None
    from app.agents.consulta.v2 import pairs

    if (back := _back_to_topic(question, history, data)) is not None:
        return back

    if (two := pairs.resolve_which_of_two(question, history, data)) is not None:
        return two
    from app.agents.consulta.v2 import convops

    for fn in (convops.resolve_list_op, convops.resolve_rollup, convops.resolve_pronoun, convops.resolve_drill_n,
               convops.resolve_client_exclusion, convops.resolve_weight, convops.resolve_backlog_period,
               convops.resolve_block_regroup, convops.resolve_whole_close, convops.resolve_vs_plan):
        if (got := fn(question, history, data)) is not None:
            return got
    for fn in (_sign_filter, _of_those, _order_them):
        if (got := fn(question, history, data)) is not None:
            return got
    if _ORDINAL_FU.match(question) or _ordinal_metric(question):
        prev = _prev(history, recover)
        if prev is not None and (got := _ordinal(question, prev, data)) is not None:
            return got
    if R.is_months_follow_up(question) or _COMPARE_WITH.match(question):
        prev = _prev(history, recover)
        if prev is None:
            return None
        got = (
            _months(question, prev, data)
            if R.is_months_follow_up(question)
            else _compare_with(question, prev, data)
        )
        if got is not None:
            return got
        if R.is_months_follow_up(question):
            return None
    lfy, why = _LFY_FU.match(question), _WHY.match(question)
    if _SMALL_ACCOUNTS.match(question):
        prev = _prev(history, recover)
        return _small_accounts(question, prev, data) if prev is not None else None
    if lfy or why:
        prev = _prev(history, recover)
        if prev is None:
            return None
        return _lfy(prev, data) if lfy else _why(question, prev, data)
    if _REGROUP.match(question) and not _CLIENTS.match(question):
        prev = _prev(history, recover)
        regrouped = _regroup(question, prev, data) if prev is not None else None
        if regrouped is not None:
            return regrouped
    swap = _SWAP.match(question) and _perimeter_of(_SWAP.match(question).group("x"))  # type: ignore[union-attr]
    if not swap and _SWAP.match(question) and (stored := prev_plan_of(history)) is not None:
        sibling = _sibling_swap(question, stored, data)
        if sibling is not None:
            return sibling
    if not swap and not _CLIENTS.match(question):
        if _METRIC_FU.match(question) and G.metrics_in_question(_METRIC_FU.match(question).group("x")):  # type: ignore[union-attr]
            prev = _prev(history, recover)
            return _metric_swap(question, prev, data) if prev is not None else None
        return None
    prev = _prev(history, recover)
    if prev is None:
        return None
    return _swap(question, prev, data) if swap else _drill(question, prev, data)
