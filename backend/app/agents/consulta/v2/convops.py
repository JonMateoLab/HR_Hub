"""Conversation operations that need the MEMBERS or the REFERENT of the previous answer (cset v2 baseline, 38 wrong-verified turns).

  members     the groups the previous listing SHOWED (ranking / comparison), recomputed from its plan with the same cuts as the
              analyzer (small accounts out, materiality, condition, n).
  list ops    «quédate solo con los negativos», «¿cuántos son?», «¿cuánto suman?», «el último», «¿cuál de esos tiene mejor
              margen?»: planned over exactly those members (an explicit filter on the listed dimension), never over the whole
              perimeter again (the planner re-ranked the whole close, so «los negativos» became five other clients).
  roll-up     «¿y en total?», «¿y en total, con todos los clusters?»: the whole close, the same metrics, no grouping.
  clarify     «el otro», «¿y el segundo?», «¿y sin ellos?», «¿y el mejor?», «el industrial» when the conversation holds no list /
              pair that the word can point to: ask, never invent a referent.

Everything is None when the question is not shaped like one of these or the previous answer is not what the word needs; the
rest of the follow-up chain (and the LLM planner) then runs as before.

TRACE: REQ FR-11 (TDS §7); ADR-0025; cset v2 baseline 2026-11-03 (listop 11 %, pronoun 22 %, clarify 29 %)
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from app.agents.consulta import catalog as C
from app.agents.consulta.semantic import fold
from app.agents.consulta.v2 import guards as G
from app.agents.consulta.v2 import rules as R
from app.analysis.analyzer import is_small_accounts
from app.analysis.contracts import DATA_INTENTS, AggregateRequest, Condition, Perimeter, Plan
from app.analysis.data_access import DataAccess, DataError
from app.analysis.materiality import is_material
from app.analysis.requester import MAX_COMPARE, request_for

LISTINGS = ("ranking_desviacion", "comparacion")
_FILLER = {"y", "e", "pero", "ahora", "entonces", "pues", "bueno", "vale", "oye"}


@dataclass
class Members:
    dim: str
    labels: list[str]
    values: list[dict[str, float | None]]
    metric: str


def _plain(text: str) -> str:
    import unicodedata

    return "".join(
        c for c in unicodedata.normalize("NFD", text.casefold()) if unicodedata.category(c) != "Mn"
    )


def _words(question: str) -> list[str]:
    return [w for w in re.findall(r"\w+", fold(question)) if w not in _FILLER]


def short(question: str, limit: int = 9) -> bool:
    return len(_words(question)) <= limit


def dev_metric_of(prev: Plan) -> str | None:
    """The deviation vs plan / LFY the previous listing showed (the sign of a list is the sign of its gap), else None."""
    return next((m for m in prev.metrics if "B/(W)" in m), None)


def members(prev: Plan, data: DataAccess) -> Members | None:
    """The groups of the previous listing, in the order it showed them (None for anything that is not a listing of one dimension)."""
    if prev.intent not in LISTINGS or prev.versus or not prev.metrics or prev.derive:
        return None
    try:
        req = request_for(prev)
    except DataError:
        return None
    if req is None or len(req.group_by) != 1:
        return None
    dim, m = req.group_by[0], req.metrics[0]
    try:
        res = data.aggregate(req)
    except DataError:
        return None
    rows = [r for r in res.rows if r.values.get(m) is not None and not is_small_accounts(r.group.get(dim))]
    if prev.intent == "ranking_desviacion":
        if prev.order == "abs":
            rows.sort(key=lambda r: (-abs(r.values.get(m) or 0.0), str(r.group)))
        rows = [r for r in rows if is_material(r, [m], plausible=prev.condition is None)]
        cond = prev.condition
        if cond is not None:
            rows = [r for r in rows if R.meets(cond.op, r.values.get(cond.metric), cond.value)]
        rows = rows[: prev.n] if prev.n else rows
    else:
        rows = [r for r in rows if is_material(r, req.metrics)][: prev.n or MAX_COMPARE]
    labels = [str(r.group[dim]) for r in rows]
    if len(labels) < 1:
        return None
    return Members(dim, labels, [dict(r.values) for r in rows], m)


def _pinned(prev: Plan, mem: Members, labels: list[str]) -> Perimeter:
    filters = {k: v for k, v in prev.perimeter.filters.items() if not _same(k, mem.dim)}
    filters[mem.dim] = labels if len(labels) > 1 else labels[0]
    return Perimeter(block=prev.perimeter.block, filters=filters)


def _same(a: str, b: str) -> bool:
    try:
        return C.resolve_dimension(a) == C.resolve_dimension(b)
    except C.ToolError:
        return False


def _validate(plan: Plan, question: str, data: DataAccess) -> Plan | None:
    from app.agents.consulta.v2.planner import PlanError, validate_plan

    try:
        out = validate_plan(plan.model_dump(), question, data, carried=plan.perimeter.filters)
    except PlanError:
        return None
    # the engine must still see exactly the pinned set (the normaliser may add «excluir pequeñas cuentas» but never drop members)
    return out


_NEG = r"negativ[oa]s?|en\s+rojo|por\s+debajo(?:\s+del\s+plan)?|que\s+(?:bajan|caen|restan|no\s+cumplen)|peor(?:es)?\s+que\s+(?:el\s+)?plan"
_POS = r"positiv[oa]s?|en\s+verde|por\s+encima(?:\s+del\s+plan)?|que\s+(?:suben|crecen|cumplen)|mejor(?:es)?\s+que\s+(?:el\s+)?plan"
_SIGN_WORD = re.compile(rf"\b(?:(?P<neg>{_NEG})|(?P<pos>{_POS}))(?=\W|$)", re.I)
_KEEP = re.compile(
    r"^\s*¿?\s*(?:y\s+)?(?:(?:qu[eé]date|qu[eé]dame|dejame|d[eé]jame|deja|mant[eé]n|conserva|filtra|ens[eé][nñ]ame|mu[eé]stra(?:me)?|dame|y)\s+)?"
    r"(?:(?:solo|s[oó]lo|[uú]nicamente)\s+)?(?:con\s+)?(?:(?:los|las)\s+)?(?:que\s+(?:est[aá]n|van|quedan)\s+)?(?:en\s+)?(?:(?:los|las)\s+)?"
    rf"(?:{_NEG}|{_POS})\s*[?.!]*\s*$",
    re.I,
)
_COUNT = re.compile(
    r"^\s*¿?\s*(?:y\s+)?cu[aá]ntos?\s+(?:(?:son|hay|quedan|est[aá]n|van|tienen|resultan)\b|(?:de\s+)?(?:esos|ellos|los\s+anteriores)\b)",
    re.I,
)
_SUM = re.compile(
    r"^\s*¿?\s*(?:y\s+)?(?:cu[aá]nto\s+(?:suman|es\s+(?:la\s+)?suma|son\s+en\s+total|hacen|suma)|suma(?:me)?(?:\s+(?:los|las|esos|esas))?(?=\s*[?.!]*\s*$)|suma(?:me)?\s+(?:los|las|esos|esas)|(?:el\s+|la\s+)?(?:suma|total)\s+de\s+(?:esos|esas|ellos|los|las))\b",
    re.I,
)
_LAST = re.compile(
    r"^\s*¿?\s*(?:y\s+)?(?:(?:el|la)\s+)?(?P<o>[uú]ltim[oa]|pen[uú]ltim[oa])\b[\s,:;-]*(?P<rest>[^?]{0,60}?)\s*[?.!]*\s*$",
    re.I,
)
_WHICH = re.compile(
    r"^\s*¿?\s*(?:y\s+)?cu[aá]l\s+(?:de\s+)?(?:esos|esas|ellos|ellas|los\s+(?:\w+\s+)?\w+|las\s+(?:\w+\s+)?\w+)\s+"
    r"(?:tiene|tienen|va|van|est[aá]|es|queda|sale)\s+(?:el\s+|la\s+)?(?P<w>mejor|peor|mayor|menor|m[aá]s\s+\w+|menos\s+\w+)\s+(?P<m>[^?¿]{2,40}?)\s*[?.!]*\s*$",
    re.I,
)


def _sign(question: str) -> str | None:
    m = _SIGN_WORD.search(question or "")
    return None if m is None else ("neg" if m.group("neg") else "pos")


def _sign_cond(metric: str, sign: str, count: bool = False) -> Condition:
    return Condition(metric=metric, op="<" if sign == "neg" else ">", value=0.0, count=count)


def _subset(mem: Members, sign: str | None, metric: str | None = None) -> list[str]:
    if sign is None:
        return mem.labels
    keep = (lambda v: v is not None and v < 0) if sign == "neg" else (lambda v: v is not None and v > 0)
    return [lab for lab, v in zip(mem.labels, mem.values, strict=True) if keep(v.get(metric or mem.metric))]


def find_list(history: Sequence[Any] | None, back: int = 5) -> Plan | None:
    """The listing the user is operating on: the latest listing plan of the last turns (a pick or a sum of its members in
    between, «el último», «¿cuánto suman?», does not replace it)."""
    from app.agents.consulta.v2.followup import prev_plan_of

    for i in range(1, min(len(history or []), back) + 1):
        p = prev_plan_of(list(history or [])[: len(history or []) - i + 1])
        if p is None:
            return None
        if (p.intent in LISTINGS and p.group_by and not p.versus) or (
            p.intent == "comparacion" and p.versus and len(p.versus) >= 3
        ):
            return p
        if p.intent not in ("valor",) and i == 1:
            return None
    return None


def _side_values(
    prev: Plan, data: DataAccess
) -> tuple[str, list[tuple[str, Perimeter, float | None]]] | None:
    """(deviation metric, [(label, perimeter, value)]) of a ranking of three or more named perimeters (the blocks)."""
    from app.agents.consulta.v2.pairs import side_label

    dev = dev_metric_of(prev)
    if dev is None or not prev.versus or len(prev.versus) < 3:
        return None
    out = []
    for per in prev.versus:
        try:
            res = data.aggregate(AggregateRequest(metrics=[dev], filters=per.filters))
        except DataError:
            return None
        out.append((side_label(per), per, res.total.get(dev)))
    first = prev.metrics[0]  # the order the answer showed them in
    vals = {}
    for lab, per, _ in out:
        try:
            vals[lab] = data.aggregate(AggregateRequest(metrics=[first], filters=per.filters)).total.get(
                first
            )
        except DataError:
            return None
    out.sort(key=lambda t: (vals[t[0]] is None, (vals[t[0]] or 0.0) * (1 if prev.order == "asc" else -1)))
    return dev, out


def _union(perimeters: list[Perimeter]) -> Perimeter | None:
    vals: list[str] = []
    for per in perimeters:
        sub = per.filters.get("Sub-Ind")
        if not sub or set(per.filters) != {"Sub-Ind"}:
            return None
        vals += sub if isinstance(sub, list) else [sub]
    return Perimeter(filters={"Sub-Ind": list(dict.fromkeys(vals))})


def _block_list_op(q: str, prev: Plan, data: DataAccess) -> Plan | None:
    got = _side_values(prev, data)
    if got is None:
        return None
    dev, sides = got
    sign = _sign(q)
    base_m = "Sales" if R.plan_families(prev.metrics) == {"sales"} else "Revenue"
    triple = [base_m, f"{base_m} Plan", f"{base_m} B/(W) Plan"]
    keep = (lambda v: v is not None and v < 0) if sign == "neg" else (lambda v: v is not None and v > 0)
    chosen = [s for s in sides if sign is None or keep(s[2])]
    if _KEEP.match(q) or _COUNT.match(q):
        if sign is None and not _COUNT.match(q):
            return None
        if not chosen:
            return None
        cond = (
            Condition(metric=dev, op="<" if sign == "neg" else ">", value=0.0, count=bool(_COUNT.match(q)))
            if sign
            else Condition(metric=dev, op=">", value=-1e18, count=True)
        )
        plan = Plan(intent="comparacion", metrics=prev.metrics, versus=[c[1] for c in sides],
                    order=prev.order, condition=cond, follow_up_of="previa")  # fmt: skip
        return _validate(plan, q, data)
    if _SUM.search(q):
        merged = _union([c[1] for c in chosen])
        if merged is None or not chosen:
            return None
        return _validate(
            Plan(intent="valor", metrics=triple, perimeter=merged, follow_up_of="previa"), q, data
        )
    last = _LAST.match(q)
    if last:
        pick = sides[-1] if _plain(last.group("o")).startswith("ultim") else sides[-2]
        return _validate(
            Plan(intent="valor", metrics=triple, perimeter=pick[1], follow_up_of="previa"), q, data
        )
    return None


def resolve_list_op(question: str, history: Sequence[Any] | None, data: DataAccess) -> Plan | None:
    """«quédate solo con los negativos», «¿cuántos son?», «¿cuánto suman?», «el último», «¿cuál de esos tiene mejor margen?»."""
    q = question or ""
    if not history or not short(q, 12):
        return None
    keep, count, total = _KEEP.match(q), _COUNT.match(q), _SUM.search(q)
    last, which = _LAST.match(q), _WHICH.match(q)
    order_them = re.search(
        r"\bord[eé]na(?:los|las|lo|la)\b|\bclasif[ií]ca(?:los|las)\b|\br[aá]nkea(?:los|las)\b", q, re.I
    )
    if not (keep or count or total or last or which or order_them):
        return None

    prev = find_list(history)
    if prev is None:
        return None
    if prev.versus:
        return _block_list_op(q, prev, data)
    mem = members(prev, data)
    if mem is None or (len(mem.labels) < 2 and not (last or which)):
        return None
    dev = dev_metric_of(prev)
    sign = _sign(q)
    base = {"follow_up_of": "previa"}
    if keep:
        if sign is None or dev is None:
            return None
        labels = _subset(
            mem, sign, dev
        )  # the members on that side of zero, named; the engine condition re-checks each one
        if not labels:
            return None
        plan = prev.model_copy(update={**base, "intent": "ranking_desviacion", "metrics": [dev], "group_by": [mem.dim],
                                       "perimeter": _pinned(prev, mem, labels), "n": None, "order": "asc" if sign == "neg" else "desc",
                                       "condition": _sign_cond(dev, sign), "derive": None})  # fmt: skip
        return _validate(plan, q, data)
    if count:
        cond = prev.condition if prev.condition is not None else None
        if sign is not None and dev is not None:
            cond = _sign_cond(dev, sign, count=True)
        elif cond is not None:
            cond = cond.model_copy(update={"count": True})
        labels = mem.labels
        if (
            cond is None
        ):  # «¿cuántos son?» after a plain top-N: that same list, whose sentence states its size
            plan = prev.model_copy(
                update={**base, "perimeter": _pinned(prev, mem, labels), "n": max(len(labels), 1)}
            )
        else:
            plan = prev.model_copy(update={**base, "intent": "ranking_desviacion", "metrics": [cond.metric], "group_by": [mem.dim],
                                           "perimeter": _pinned(prev, mem, labels), "n": None, "condition": cond,
                                           "order": "asc" if cond.op in ("<", "<=") else "desc", "derive": None})  # fmt: skip
        return _validate(plan, q, data)
    if (
        total and dev is None
    ):  # a list of a LEVEL (Missing Rev, Revenue...): the sum of that metric over its members
        level = mem.metric
        if (
            level.endswith(" Plan")
            or "B/(W)" in level
            or R.metric_family(level) is None
            or C.resolve_metric(level).unit not in ("k$", "k€")
        ):
            return None
        return _validate(
            Plan(
                intent="valor",
                metrics=[level],
                perimeter=_pinned(prev, mem, mem.labels),
                follow_up_of="previa",
            ),
            q,
            data,
        )
    if total:
        if dev is None:
            return None
        labels = _subset(mem, sign, dev)
        if not labels:
            return None
        base_m = "Sales" if R.plan_families(prev.metrics) == {"sales"} else "Revenue"
        metrics = (
            [base_m, f"{base_m} Plan", f"{base_m} B/(W) Plan"] if dev == f"{base_m} B/(W) Plan" else [dev]
        )
        plan = Plan(
            intent="valor", metrics=metrics, perimeter=_pinned(prev, mem, labels), follow_up_of="previa"
        )
        return _validate(plan, q, data)
    if last:
        rest = last.group("rest") or ""
        if mem.labels is None or len(mem.labels) < 2:
            return None
        pick = [mem.labels[-1] if _plain(last.group("o")).startswith("ultim") else mem.labels[-2]]
        named = G.metrics_in_question(rest)
        wants_abs = bool(re.search(r"\bk\s*\$|\bk\s*€|en\s+(?:valor|importe|absoluto)", rest, re.I))
        metric = named[0] if named else (dev or prev.metrics[0])
        if wants_abs and dev:
            metric = dev
        metrics = [metric]
        if metric.endswith("B/(W) Plan"):
            b = metric.split(" B/(W)")[0]
            metrics = [b, f"{b} Plan", metric]
        plan = Plan(
            intent="valor", metrics=metrics, perimeter=_pinned(prev, mem, pick), follow_up_of="previa"
        )
        return _validate(plan, q, data)
    if order_them:
        if len(mem.labels) < 2:
            return None
        from app.agents.consulta.v2.followup import _words_order

        named = G.metrics_in_question(q)
        metric = named[0] if named else mem.metric
        order = _words_order(q, metric) or ("asc" if "B/(W)" in metric else "desc")
        plan = Plan(intent="comparacion", metrics=[metric], group_by=[mem.dim], order=order,
                    perimeter=_pinned(prev, mem, mem.labels), follow_up_of="previa")  # fmt: skip
        return _validate(plan, q, data)
    if which:
        if len(mem.labels) < 2:
            return None
        named = G.metrics_in_question(which.group("m"))
        if not named:
            return None
        metric = named[0]
        if metric == "Contract CI" and re.search(r"\bmargen\b|\bcci\b", which.group("m"), re.I):
            metric = "CCI%"
        worst = bool(re.match(r"peor|menor|menos", fold(which.group("w"))))
        plan = Plan(intent="comparacion", metrics=[metric], group_by=[mem.dim], order="asc" if worst else "desc",
                    perimeter=_pinned(prev, mem, mem.labels), follow_up_of="previa")  # fmt: skip
        return _validate(plan, q, data)
    return None


# ---------------------------------------------------------------- roll-up
_ROLLUP = re.compile(
    r"^\s*¿?\s*(?:(?:y|e|pero|ahora)\s+)?(?:(?:en|con|contra|frente\s+a|vs\.?)\s+)?(?:el\s+|la\s+)?(?:total|conjunto|global)\b"
    r"(?:\s*[,:;]?\s*(?:con\s+todos?\s+(?:los\s+|las\s+)?[\wáéíóúñ/ -]{1,25}?|de\s+(?:todo\s+)?spp|spp(?:\s+entero)?|(?:de\s+)?todo\s+(?:el\s+)?(?:cierre|spp)|en\s+general))?\s*[?.!]*\s*$",
    re.I,
)


def resolve_rollup(question: str, history: Sequence[Any] | None, data: DataAccess) -> Plan | None:
    """«¿y en total, con todos los clusters?»: the previous metrics over the whole close (no filter, no grouping)."""
    from app.agents.consulta.v2.followup import prev_plan_of

    if not history or not _ROLLUP.match(question or ""):
        return None
    prev = prev_plan_of(history)
    if (
        prev is None
        or prev.intent not in (*LISTINGS, "valor", "detalle", "composicion", "puente_desviacion", "causas")
        or not prev.metrics
    ):
        return None
    if prev.versus or prev.derive:
        return None
    metrics = list(prev.metrics)
    if (
        prev.intent in ("detalle", *LISTINGS, "composicion", "puente_desviacion", "causas")
        and len(metrics) == 1
    ):
        m = metrics[0]
        if m.endswith("B/(W) Plan") and m.split(" B/(W)")[0] in ("Revenue", "Sales", "Contract CI"):
            b = m.split(" B/(W)")[0]
            metrics = [b, f"{b} Plan", m]
    plan = Plan(intent="valor", metrics=metrics, follow_up_of="previa")
    from app.agents.consulta.v2.planner import PlanError, validate_plan

    try:
        return validate_plan(plan.model_dump(), question, data)
    except PlanError:
        return None


# ---------------------------------------------------------------- clarifications
_OTHER = re.compile(
    r"^\s*¿?\s*(?:(?:y|e|pero|ahora)\s+)?(?:(?:sin|con|comparad[oa]\s+con|frente\s+a|contra|vs\.?)\s+)?(?:el|la|lo)\s+otr[oa]\b(?:\s+(?:grande|cliente|bloque|cartera|segmento|cluster|pa[ií]s))?\s*[?.!]*\s*$"
    r"|^\s*¿?\s*(?:(?:y|e|pero|ahora)\s+)?(?:comparad[oa]\s+con|frente\s+a|contra|vs\.?)\s+(?:el|la)\s+otr[oa]\s*[?.!]*\s*$",
    re.I,
)
_THEY = re.compile(
    r"^\s*¿?\s*(?:y\s+)?(?:(?:sin|con|solo|s[oó]lo|quitando|quita(?:ndo)?)\s+)(?:ellos|ellas|esos|esas|los\s+anteriores|las\s+anteriores)\s*[?.!]*\s*$",
    re.I,
)
_SUPER = re.compile(r"^\s*¿?\s*(?:(?:y|e|pero|ahora)\s+)?(?:el|la)\s+(?:mejor|peor)\s*[?.!]*\s*$", re.I)
_ORD_BARE = re.compile(
    r"^\s*¿?\s*(?:(?:y|e|pero|ahora)\s+)?(?:(?:el|la)\s+)?(?:primer[oa]?|segund[oa]|tercer[oa]?|cuart[oa]|quint[oa]|[uú]ltim[oa])\s*[?.!]*\s*$",
    re.I,
)

_CLARIFY_OTHER = (
    "¿A qué te refieres con «el otro»? En esta conversación no hay un segundo elemento con el que compararlo. Dime cuál "
    "(un cliente, un bloque, un Sub-CG, un cluster) y la métrica, y te lo saco."
)
_CLARIFY_THEY = (
    "¿A quiénes te refieres con «ellos»? La respuesta anterior es una sola cifra o un solo elemento, no una lista. "
    "Dime qué clientes o grupos quieres quitar o comparar, y de qué métrica."
)
_CLARIFY_SUPER = (
    "¿El mejor (o el peor) de qué? La respuesta anterior es una sola cifra, no una lista de grupos. Dime la métrica "
    "(Revenue, Missing Rev, backlog, margen...) y si es por cliente, por Sub-CG o por cluster, y si «mejor» es el que más o el que menos tiene."
)
_CLARIFY_ORD = (
    "¿A qué te refieres con ese puesto? La respuesta anterior no es una lista ordenada. Dime qué ranking quieres "
    "(métrica y agrupación, por ejemplo «los 5 clientes con más Revenue») y te doy ese elemento."
)
_CLARIFY_INDUSTRIAL = (
    "«Industrial» puede ser tres cosas distintas: el cluster Industrial Equipment, el Sub-CG IE, o la industria Industrials "
    "(A&D, AUTO SUPP, I&S, IE y MOBILITY). ¿A cuál te refieres?"
)
_INDUSTRIAL = re.compile(
    r"^\s*¿?\s*(?:(?:y|e|pero)\s+)?(?:ahora\s+)?(?:(?:en|con|para)\s+)?(?:el|lo|la)\s+industrial(?:es)?\s*[?.!]*\s*$",
    re.I,
)


def referent_clarification(question: str, history: Sequence[Any] | None) -> str | None:
    """A clarification text when the question points at a referent the conversation does not hold, else None."""
    from app.agents.consulta.v2.followup import prev_plan_of

    q = question or ""
    if not history:
        return None
    prev = prev_plan_of(history)
    two_sides = prev is not None and bool(prev.versus) and len(prev.versus) == 2
    shown = _shown_members(prev)
    if _OTHER.match(q) and not two_sides:
        return _CLARIFY_OTHER
    if _INDUSTRIAL.match(q):
        return _CLARIFY_INDUSTRIAL
    if _THEY.match(q) and shown < 2:
        return _CLARIFY_THEY
    if _SUPER.match(q) and shown < 2 and not (prev is not None and prev.intent == "alertas"):
        return _CLARIFY_SUPER
    if _ORD_BARE.match(q) and shown < 2 and prev is not None and prev.intent not in ("alertas", "acciones"):
        return _CLARIFY_ORD
    return None


def _shown_members(prev: Plan | None) -> int:
    """How many groups the previous answer listed (0 for a single figure; the planned cut for a listing)."""
    if prev is None or prev.versus:
        return 2 if prev is not None and prev.versus else 0
    if prev.intent in ("ranking_desviacion", "comparacion", "composicion", "detalle") and prev.group_by:
        return 99 if prev.n != 1 else 1
    return 0


def aggregate_for(plan: Plan, data: DataAccess) -> Any:
    req = request_for(plan)
    return data.aggregate(req) if isinstance(req, AggregateRequest) else None


# ---------------------------------------------------------------- pronouns and «sus N mayores clientes»
CLIENT_DIM = "Master Client Level 1 Name"
_NUM = {
    "dos": 2,
    "tres": 3,
    "cuatro": 4,
    "cinco": 5,
    "seis": 6,
    "siete": 7,
    "ocho": 8,
    "nueve": 9,
    "diez": 10,
}
_PRON = re.compile(
    r"^\s*¿?\s*(?:y\s+)?(?:(?:ese|esa|este|esta)\s+(?:cliente|bloque|cluster|grupo|sub-?cg|segmento|pa[ií]s)\b\s*(?P<rest1>[^?¿]*)"
    r"|(?:su|sus)\s+(?P<rest2>[^?¿]*)|cu[aá]nto\s+(?P<rest3>[^?¿]*?)\s+tiene)\s*[?.!]*\s*$",
    re.I,
)
_DRILL_N = re.compile(
    r"^\s*¿?\s*(?:y\s+)?(?:sus|los|las)\s+(?P<n>\w+)\s+(?:mayores|principales|mejores|peores|m[aá]s\s+grandes)\s+clientes\s*[?.!]*\s*$",
    re.I,
)


def resolve_pronoun(question: str, history: Sequence[Any] | None, data: DataAccess) -> Plan | None:
    """«¿y ese cliente en Sales?», «¿y su backlog?», «¿y cuánto missing rev tiene?» after an answer that named ONE subject (a
    ranking whose leader the question was about): that subject, the other metric. Never the ranking again (the planner re-ranked
    all clients by the new metric and named another leader)."""
    from app.agents.consulta.v2 import followup as FU

    m = _PRON.match(question or "")
    if m is None or not history:
        return None
    rest = (m.group("rest1") or m.group("rest2") or m.group("rest3") or "").strip()
    prev = FU.prev_plan_of(history)
    if prev is None or prev.intent not in LISTINGS or prev.versus or prev.n not in (None, 1):
        return None
    named = G.metrics_in_question(rest)
    if not named:
        return None
    mem = members(prev, data)
    if mem is None or not mem.labels:
        return None
    pseudo = Plan(intent="valor", metrics=list(prev.metrics), perimeter=_pinned(prev, mem, [mem.labels[0]]))
    rest = re.sub(r"^(?:en|de|del|con)\s+", "", rest, flags=re.I)
    return FU._metric_swap(f"¿y {rest}?", pseudo, data)


def resolve_drill_n(question: str, history: Sequence[Any] | None, data: DataAccess) -> Plan | None:
    """«¿y sus tres mayores clientes?» after a figure of one perimeter: its N largest clients by Revenue (the perimeter kept)."""
    from app.agents.consulta.v2 import followup as FU

    m = _DRILL_N.match(question or "")
    if m is None or not history:
        return None
    n = _NUM.get(_plain(m.group("n"))) or (int(m.group("n")) if m.group("n").isdigit() else None)
    prev = FU.prev_plan_of(history)
    if (
        n is None
        or prev is None
        or prev.intent != "valor"
        or not (prev.perimeter.filters or prev.perimeter.block)
    ):
        return None
    asc = bool(re.search(r"peores", question, re.I))
    plan = Plan(intent="ranking_desviacion", metrics=["Revenue"], group_by=[CLIENT_DIM], n=n, order="asc" if asc else "desc",
                perimeter=Perimeter(block=prev.perimeter.block, filters=dict(prev.perimeter.filters)), follow_up_of="previa")  # fmt: skip
    return _validate(plan, question, data)


# ---------------------------------------------------------------- «sin Sanofi», «quitando los clientes de menos de 100 k$»
_EXCL_MARK = "exclusión de clientes"
_EXCL_VALUES_MARK = "exclusión de valores"
_EXCL = re.compile(
    r"^\s*¿?\s*(?:y\s+)?(?:tambi[eé]n\s+)?(?:sin|quitando|excluyendo|excepto|menos)\s+(?:contar\s+|incluir\s+|a\s+)?(?:el\s+cliente\s+|los\s+clientes\s+)?"
    r"(?P<x>[^?¿]{2,60}?)\s*[?.!]*\s*$|^\s*¿?\s*(?:y\s+)?(?:qu[ií]ta(?:me)?|excluye|saca)\s+(?:a\s+)?(?P<y>[^?¿]{2,60}?)\s*[?.!]*\s*$",
    re.I,
)
_EXCL_BELOW = re.compile(
    r"^\s*¿?\s*(?:y\s+)?(?:(?:sin|quitando|excluyendo|quita(?:me)?)\s+)(?:todos\s+)?(?:los\s+)?clientes\s+(?:de\s+)?(?:menos|por\s+debajo|menores)\s+(?:de\s+)?(?P<v>\d[\d.,]*)\s*(?:k\s*\$|k\s*€|mil)?"
    r"\s*(?:de\s+(?P<m>revenue|sales|ventas|ingresos))?\s*[?.!]*\s*$",
    re.I,
)
_NOT_CLIENT = re.compile(
    r"peque[ñn]|\bcuentas\b|not\s+assigned|missing|\bplan\b|\ba[ñn]o\b|\blfy\b|\bmes\b|\bpy\b|sub-?cg|\bportugal\b|\bspain\b|\bespa[ñn]a\b|\bpa[ií]s\b",
    re.I,
)


def _client_members(
    filters: dict[str, Any], data: DataAccess, metric: str = "Revenue"
) -> list[tuple[str, float | None]]:
    try:
        res = data.aggregate(
            AggregateRequest(
                metrics=[metric], filters=filters, group_by=[CLIENT_DIM], order_by=metric, order="desc"
            )
        )
    except DataError:
        return []
    return [(str(r.group[CLIENT_DIM]), r.values.get(metric)) for r in res.rows
            if r.group.get(CLIENT_DIM) and not is_small_accounts(r.group.get(CLIENT_DIM))]  # fmt: skip


def resolve_client_exclusion(question: str, history: Sequence[Any] | None, data: DataAccess) -> Plan | None:
    """«sin Sanofi ni Novartis» / «quitando los clientes de menos de 100 k$ de revenue» after a figure or listing of a perimeter:
    the same metric(s) over the perimeter's OTHER clients, named explicitly (the engine has no negative filter, and the planner
    answered «no he entendido» or the whole close without the exclusion)."""
    from app.agents.consulta.v2 import followup as FU

    q = question or ""
    if not history:
        return None
    below = _EXCL_BELOW.match(q)
    named = None if below else _EXCL.match(q)
    if not below and not named:
        return None
    prev = FU.prev_plan_of(history)
    if prev is None or prev.intent not in (
        "valor",
        "comparacion",
        "ranking_desviacion",
        "detalle",
        "puente_desviacion",
        "causas",
    ):
        return None
    if prev.versus or not prev.metrics and prev.intent != "puente_desviacion":
        return None
    base = prev
    if below:  # «se parte del perímetro completo»: not accumulated with the earlier exclusions
        for i in range(1, min(len(history), 6) + 1):
            p = FU.prev_plan_of(list(history)[: len(history) - i + 1])
            if p is None or p.follow_up_of != _EXCL_MARK:
                base = p or prev
                break
        if base.follow_up_of == _EXCL_MARK:
            return None
        metric = {"sales": "Sales", "ventas": "Sales"}.get(
            (below.group("m") or "revenue").casefold(), "Revenue"
        )
        thr = float(below.group("v").replace(".", "").replace(",", "."))
        keep = [
            lab
            for lab, v in _client_members(base.perimeter.filters, data, metric)
            if v is not None and v >= thr
        ]
    else:
        raw = (named.group("x") or named.group("y") or "").strip()  # type: ignore[union-attr]
        if _NOT_CLIENT.search(raw) or G.metrics_in_question(raw):
            return None
        parts = [p.strip(" ,") for p in re.split(r"\s+ni\s+|\s+y\s+|\s+e\s+|,", raw) if p.strip(" ,")]
        gone: set[str] = set()
        for part in parts:
            try:
                got = data.canonical_filters({CLIENT_DIM: part})
            except (DataError, C.ToolError):
                return None
            val = got.get(CLIENT_DIM) if isinstance(got, dict) else None
            if not val:
                return None
            gone |= {str(x) for x in (val if isinstance(val, list) else [val])}
        members_ = [lab for lab, _ in _client_members(base.perimeter.filters, data)]
        if not gone & set(members_):
            return None  # the named client is not in the perimeter: nothing to remove, the planner / verifier decide
        keep = [lab for lab in members_ if lab not in gone]
    if not keep:
        return None
    filters = {k: v for k, v in base.perimeter.filters.items() if not _same(k, CLIENT_DIM)}
    filters[CLIENT_DIM] = keep
    plan = base.model_copy(
        update={
            "perimeter": Perimeter(block=base.perimeter.block, filters=filters),
            "follow_up_of": _EXCL_MARK,
        }
    )
    return _validate(
        plan, "seguimiento", data
    )  # the names in the question are the exclusion, not entities to keep


def effective_history(history: Sequence[Any] | None) -> Sequence[Any] | None:
    """The conversation without its trailing turns that left no plan («no he entendido», a clarification): a follow-up refers to
    the last answer that had one (cset K38: «¿y en Sales?» re-planned the question that was not understood). A history with no
    plan at all (golden, API replays) is returned as it came."""
    from app.agents.consulta.v2.followup import prev_plan_of

    items = list(history or [])
    if not items or prev_plan_of(items) is not None:
        return history
    for i in range(len(items) - 1, -1, -1):
        if prev_plan_of(items[: i + 1]) is not None:
            return items[: i + 1]
    return history


# ---------------------------------------------------------------- «¿cuánto pesa el primero sobre el total?»
_WEIGHT = re.compile(
    r"^\s*¿?\s*(?:y\s+)?cu[aá]nto\s+(?:pesa|pesan|representa|representan|supone|suponen|aporta|aportan)\s+(?:el\s+|la\s+|ese\s+|esa\s+)?"
    r"(?:primer[oa]?|mayor|peor|principal|l[ií]der|cliente|ese|esa)?\s*[\w\s]{0,30}?\s*(?:sobre|en|del|de)\s+(?:el\s+)?total\b[^?¿]{0,40}\s*[?.!]*\s*$",
    re.I,
)


def resolve_weight(question: str, history: Sequence[Any] | None, data: DataAccess) -> Plan | None:
    """«¿y cuánto pesa el primero sobre el total del cluster?» after a «por qué» / ranking: the clients' contributions to the
    total with the leader's weight (a decomposition does not answer a weight question)."""
    from app.agents.consulta.v2 import followup as FU

    if not history or not _WEIGHT.match(question or ""):
        return None
    prev = FU.prev_plan_of(history)
    if prev is None or prev.intent not in (
        "causas",
        "ranking_desviacion",
        "comparacion",
        "valor",
        "composicion",
        "puente_desviacion",
    ):
        return None
    if prev.versus or not prev.metrics:
        return None
    metric = FU._drill_metric(prev) or prev.metrics[0]
    if prev.intent in ("ranking_desviacion", "comparacion") and CLIENT_DIM not in (prev.group_by or []):
        return None
    plan = Plan(intent="composicion", metrics=[metric], group_by=[CLIENT_DIM], follow_up_of="previa",
                perimeter=Perimeter(block=prev.perimeter.block, filters=dict(prev.perimeter.filters)))  # fmt: skip
    return _validate(plan, question, data)


# ---------------------------------------------------------------- backlog period, blocks regroup, whole close
_BACKLOG_PERIOD = re.compile(
    r"^\s*¿?\s*(?:no[,;:.]?\s+)?(?:(?:y|e|pero|ahora)\s+)?(?:(?:me\s+refer[ií]a\s+a|quer[ií]a|es|era)\s+)?(?:el|lo)\s+(?:del?\s+)?"
    r"(?:(?P<cur>a[ñn]o\s+fiscal\s+en\s+curso|a[ñn]o\s+en\s+curso|a[ñn]o\s+fiscal\s+actual|a[ñn]o\s+actual|ejercicio\s+(?:en\s+curso|actual)|fy\s*actual)"
    r"|(?P<nxt>siguiente(?:\s+a[ñn]o(?:\s+fiscal)?)?|pr[oó]ximo(?:\s+a[ñn]o(?:\s+fiscal)?)?|a[ñn]o\s+(?:que\s+viene|siguiente)))\s*[?.!]*\s*$",
    re.I,
)


def resolve_backlog_period(question: str, history: Sequence[Any] | None, data: DataAccess) -> Plan | None:
    """«No, el del año fiscal en curso» / «¿y el del siguiente?» after a backlog figure: the same perimeter, that year's backlog."""
    from app.agents.consulta.v2 import followup as FU

    m = _BACKLOG_PERIOD.match(question or "")
    if m is None or not history:
        return None
    prev = FU.prev_plan_of(history)
    if prev is None or prev.intent != "valor" or not prev.metrics or prev.versus:
        return None
    if R.plan_families(prev.metrics) != {"backlog"}:
        return None
    metric = "Current FY Backlog" if m.group("cur") else "Next FY Backlog"
    plan = prev.model_copy(update={"metrics": [metric], "follow_up_of": "previa", "derive": None})
    return _validate(plan, question, data)


_BLOCK_REGROUP = re.compile(
    r"^\s*¿?\s*(?:(?:y|e|pero|ahora)\s+)?(?:(?:por|a\s+nivel\s+de|seg[uú]n)\s+)bloques?\s*(?:de\s+responsable)?\s*[?.!]*\s*$",
    re.I,
)


def resolve_block_regroup(question: str, history: Sequence[Any] | None, data: DataAccess) -> Plan | None:
    """«¿y por bloque?» after a ranking / figure: the same metric over the Responsable blocks (each is a Sub-Ind set: a ranking
    of named perimeters, cut to the previous top-N)."""
    from app.agents.consulta.v2 import followup as FU
    from app.agents.consulta.v2 import pairs

    if not history or not _BLOCK_REGROUP.match(question or ""):
        return None
    prev = FU.prev_plan_of(history)
    if prev is None or prev.intent not in (*LISTINGS, "valor", "detalle") or prev.versus or not prev.metrics:
        return None
    if prev.perimeter.block or prev.perimeter.filters:
        return None  # blocks of a sub-perimeter: the planner / verifier decide
    metrics = [m for m in prev.metrics if not m.endswith(" Plan")][:2] or prev.metrics[:1]
    sides = [pairs._block_perimeter(c, data) for c in pairs.B.codes()]
    plan = Plan(intent="comparacion", metrics=metrics, versus=sides, order=prev.order if prev.order in ("asc", "desc") else "desc",
                n=prev.n, follow_up_of="previa")  # fmt: skip
    from app.agents.consulta.v2.planner import PlanError, validate_plan

    try:
        return validate_plan(plan.model_dump(), question, data)
    except PlanError:
        return None


_WHOLE = re.compile(
    r"\b(?:total\s+de\s+spp|de\s+spp\s+(?:entero|completo|total)|spp\s+(?:entero|completo|en\s+total)|todo\s+(?:el\s+)?(?:cierre|spp)|"
    r"el\s+total\s+(?:del\s+)?(?:cierre|spp)|(?:en|a)\s+nivel\s+(?:spp|total))\b",
    re.I,
)


def wants_whole_close(question: str) -> bool:
    return bool(_WHOLE.search(question or ""))


def resolve_whole_close(question: str, history: Sequence[Any] | None, data: DataAccess) -> Plan | None:
    """«Ahora el Sales total de SPP, por favor» in the middle of a conversation about a block: the metric named over the whole
    close, never the perimeter of the previous answer (a reset phrase drops the inheritance)."""
    from app.agents.consulta.v2.planner import PlanError, validate_plan

    q = question or ""
    if not history or not wants_whole_close(q) or not short(q, 12):
        return None
    named = G.requested_metrics(q)
    if not named or len(named) > 2:
        return None
    if re.search(
        r"\bpor\s+(?:cliente|sub-?cg|cluster|bloque|segmento)|\btop\b|\bm[aá]s\b|\bpeor|\bmejor|\bquita|\bsin\b",
        q,
        re.I,
    ):
        return None
    if re.search(r"\bplan\b|presupuesto|a[ñn]o\s+pasado|\blfy\b|desviaci", q, re.I):
        return None
    plan = Plan(intent="valor", metrics=named, follow_up_of=None)
    try:
        return validate_plan(plan.model_dump(), q, data)
    except PlanError:
        return None


_VS_PLAN = re.compile(
    r"^\s*¿?\s*(?:(?:y|e|pero|ahora)\s+)?(?:(?:en|con)\s+)?(?:contra|frente\s+al?|vs\.?|respecto\s+(?:a|al)|comparad[oa]s?\s+con|comparando\s+con)\s+(?:el\s+)?"
    r"(?:plan|presupuesto|budget)\s*[?.!]*\s*$",
    re.I,
)


def resolve_vs_plan(question: str, history: Sequence[Any] | None, data: DataAccess) -> Plan | None:
    """«¿y contra plan?» after a level (Revenue, Sales, CCI%) of ONE perimeter: that perimeter against its plan. The inherited
    perimeter is the previous answer's, whatever an earlier turn of the conversation asked."""
    from app.agents.consulta.v2 import followup as FU

    if not history or not _VS_PLAN.match(question or ""):
        return None
    prev = FU.prev_plan_of(history)
    if prev is None or prev.intent != "valor" or not prev.metrics or prev.versus or prev.derive:
        return None
    fam = R.plan_families(prev.metrics)
    if any("B/(W)" in m or m.endswith(" Plan") for m in prev.metrics) or len(fam) != 1:
        return None
    if fam == {"margin"}:
        metrics = ["CCI%", "CCI% Plan", "CCI% B/(W) Plan"]
    elif fam <= {"revenue", "sales"}:
        base = "Sales" if fam == {"sales"} else "Revenue"
        metrics = [base, f"{base} Plan", f"{base} B/(W) Plan"]
    else:
        return None
    plan = prev.model_copy(update={"metrics": metrics, "follow_up_of": "previa"})
    return _validate(plan, question, data)


# ---------------------------------------------------------------- «sin contar Top Client»: an exclusion must never become a filter FOR it
_EXC_CUE = re.compile(
    r"(?<![\w/])(?:sin\s+(?:contar|incluir|considerar)|sin|excepto|salvo|excluyendo|quitando|descontando)\s+(?:(?:a|de)\s+)?(?:(?:el|la|los|las)\s+)?(?P<tail>[^,.?¿;]{2,60})",
    re.I,
)


def excluded_words(question: str) -> list[str]:
    """The names a question removes («sin contar Top Client», «excepto Spain ni Portugal»), folded."""
    out: list[str] = []
    for m in _EXC_CUE.finditer(question or ""):
        for part in re.split(r"\s+ni\s+|\s+y\s+|\s+e\s+|\s+o\s+", m.group("tail")):
            w = fold(part.strip())
            if w:
                out.append(w)
    return out


def _vals(v: Any) -> list[str]:
    return [str(x) for x in (v if isinstance(v, list) else [v])]


def inverted_exclusion_reasons(question: str, plan: Plan) -> list[str]:
    gone = set(excluded_words(question))
    if not gone or plan.intent not in DATA_INTENTS:
        return []
    out = []
    for k, v in plan.perimeter.filters.items():
        vals = _vals(v)
        if len(vals) <= 3 and any(fold(x) in gone for x in vals) and not _is_client_exclusion_plan(plan):
            out.append(
                f"la pregunta quita «{', '.join(x for x in vals if fold(x) in gone)}» y el plan lo usa como filtro a favor ({k})"
            )
    return out


def _is_client_exclusion_plan(plan: Plan) -> bool:
    return plan.follow_up_of == _EXCL_MARK


def repair_inverted_exclusion(question: str, plan: Plan, data: DataAccess) -> Plan:
    """The planner turned «los tres clusters con más revenue, sin contar Top Client» into Sub-CG = Top Client (an inclusion).
    When the excluded name is a value of the ranked dimension, that dimension is filtered to its OTHER values (the engine has no
    negative filter) and the inverted filter goes; anything else is left to the verifier."""
    gone = set(excluded_words(question))
    if (
        not gone
        or plan.intent not in ("ranking_desviacion", "comparacion", "composicion", "detalle")
        or not plan.group_by
    ):
        return plan
    filters = dict(plan.perimeter.filters)
    changed = False
    for gdim in plan.group_by:
        try:
            values = [str(x) for x in data.dimension_values(gdim, limit=100_000)]  # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001  (a data access without that dimension simply has nothing to repair)
            continue
        hit = [x for x in values if fold(x) in gone]
        if not hit:
            continue
        for k in [
            k for k, v in filters.items() if any(fold(x) in gone for x in _vals(v)) and len(_vals(v)) <= 3
        ]:
            del filters[k]
        rest = [x for x in values if fold(x) not in gone and not is_small_accounts(x)]
        if rest and not any(_same(k, gdim) for k in filters):
            filters[gdim] = rest
            changed = True
    if not changed:
        return plan
    return plan.model_copy(
        update={
            "perimeter": plan.perimeter.model_copy(update={"filters": filters}),
            "follow_up_of": plan.follow_up_of or _EXCL_VALUES_MARK,
        }
    )


_SUPERLATIVE_Q = re.compile(
    r"\b(?:el|la)\s+(?:que\s+)?(?:m[aá]s|menos|mayor|menor|mejor|peor)\b|\btop\b|\bm[aá]s\s+(?:alto|bajo|grande)\b",
    re.I,
)


def degenerate_listing_reasons(question: str, plan: Plan) -> list[str]:
    """A superlative («el que más tiene», «el mayor») planned as a ranking of ONE group (the perimeter is already filtered to a
    single value of the dimension it ranks) names the entity of the previous answer as the winner of itself (cset K61)."""
    if (
        plan.intent not in LISTINGS
        or not plan.group_by
        or plan.versus
        or not _SUPERLATIVE_Q.search(question or "")
    ):
        return []
    for gd in plan.group_by:
        for k, v in plan.perimeter.filters.items():
            if _same(k, gd) and len(_vals(v)) == 1 and fold(_vals(v)[0]) not in fold(question or ""):
                return [
                    f"el ranking por {gd} está acotado a un único valor ({_vals(v)[0]}): el «mayor / mejor» sería él mismo"
                ]
    return []


_ALERTS_Q = re.compile(r"\balertas?\b", re.I)


def alerts_asked_reasons(question: str, plan: Plan) -> list[str]:
    """«¿y alertas de cada uno?» answered with a Revenue comparison names no alert at all: the alerts of the perimeters are the answer."""
    if plan.intent in (
        "comparacion",
        "valor",
        "ranking_desviacion",
        "composicion",
        "detalle",
    ) and _ALERTS_Q.search(question or ""):
        if not re.search(r"\b(?:por\s+qu[eé]|cu[aá]nt[oa]s?|umbral|regla|cuando)\b", question or "", re.I):
            return ["la pregunta pide alertas y el plan es una consulta de cifras, no alertas"]
    return []
