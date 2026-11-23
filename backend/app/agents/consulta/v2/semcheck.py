"""Semantic verifier of Consulta v2 (g18): the numeric verifier (`verify.py`) only proves that every figure EXISTS in
the evidence; the independent evaluation scored 37/37 «verified» with 5 wrong answers. These checks catch what that
cannot, all deterministic and independent of the planner:

  (a) magnitude: a figure implausible for its unit (pp beyond ±100, % beyond ±1000, k$/k€ beyond the largest total
      of the perimeter) is an engine artefact (tiny base), never an answer; it applies to the figures of the
      components (KPI card, table cells) too, not only to the text;
  (b) completeness: a threshold / count question («B2B por debajo de 0,5») recomputed from the question alone; the
      answer must name every row of the engine's set (up to the list cap) and no row outside it;
  (c) metric: the plan's metric family must be one the question names (a vs-LFY question about clients without the
      margin named means Revenue / Sales, never CCI% pp);
  (d) routing: an action question or a «¿y el año pasado?» follow-up must never end in «sin fuente / fuera de alcance»;
  (e) claims: «X lidera / es el mayor» (or the lowest) must name the engine's extreme of the ranked metric;
  (f) requested metrics: a question naming N metrics («Revenue y CCI% por cluster») needs all N in the plan and in
      the answer (prose or component), none declared «no viene en este paquete»; a table that holds fewer rows than
      its groups while the user asked for no top-N is a truncated answer (fit audit #5);
  (h) follow-up fidelity (metric kept, named dimension present, «sin pequeñas cuentas» = the bridge) and a ranking of
      zeros under a non-zero total;
  (l) «este mes» (the loaded close) answered as «otro periodo»; a non-answer («No he entendido») is never verified;
  (k) explanation reconciliation (small accounts + groups + rest = the gap) and composition coverage;
  (j) metric identity inside a family (año en curso / total, margen = rate, «en euros», BD% Rev);
  (i) perimeter provenance: every filter traceable to the question, the previous plan or a product default;
  (m) misleading conclusions (round 3, qset P13): a BD B/(W) of 0,00 under a BD Plan of 0 is «sin plan de BD», never
      «sin desviación»; the annual backlog is not compared with the plan of the month («supera con holgura»); a
      coherence alert the engine lists is never denied;
  (g) capability denials (bank baseline 2026-10-28, P1): «el paquete no trae el recuento / los meses de backlog por
      cliente» about what the engine computes is rejected (`denial_reasons`).

TRACE: REQ FR-11, FR-13 (TDS §7, §12); NFR-07; ADR-0006, ADR-0025; independent evaluation g18
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any

from app.agents.consulta import verify as V
from app.agents.consulta.semantic import fold
from app.agents.consulta.v2 import convops as CO
from app.agents.consulta.v2 import guards as G
from app.agents.consulta.v2 import rules as R
from app.analysis.analyzer import analyze, is_small_accounts
from app.analysis.contracts import DATA_INTENTS, AggregateRequest, Plan
from app.analysis.data_access import DataAccess, DataError
from app.analysis.materiality import is_material
from app.analysis.requester import CLIENT_DIM, gather, request_for

MAX_PP = 100.0
MAX_PCT = 1000.0
_FIG = re.compile(r"(?<![\w.,/#-])(?P<num>[−–-]?\d[\d.,]*)\s*(?P<unit>pp|%|k\$|k€)(?![\w])")
_GENERIC = {"grupo", "group", "holding", "holdings", "international", "sa", "sl", "slu", "sau", "ltd", "limited",
            "corp", "corporation", "corporacion", "inc", "plc", "gmbh", "bv", "nv", "the", "de", "del", "la", "el",
            "los", "las", "y", "e", "and", "ag", "co", "spa", "s", "a", "c"}  # fmt: skip
_HIGH = re.compile(
    r"\*\*(?P<lab>[\wÁÉÍÓÚÑáéíóúñ&][^*\n]{1,79}?)\*\*[^.\n]{0,60}?\b(?:lidera|encabeza|es\s+el\s+(?:mayor|más\s+alto)|con\s+el\s+(?:mayor|más\s+alto)|el\s+más\s+alto)",
    re.I,
)
_LOW = re.compile(
    r"\*\*(?P<lab>[\wÁÉÍÓÚÑáéíóúñ&][^*\n]{1,79}?)\*\*[^.\n]{0,60}?\b(?:cierra\s+la\s+lista|es\s+el\s+(?:menor|más\s+bajo)|con\s+el\s+(?:menor|más\s+bajo)|el\s+más\s+bajo)",
    re.I,
)


def _value(token: str) -> float | None:
    cands = V.candidates(token)
    return abs(cands[0][0]) if cands else None


# ---------------------------------------------------------------- (a) magnitude
def _money_totals(filters: Any, data: DataAccess) -> dict[str, float]:
    usd = data.aggregate(
        AggregateRequest(
            metrics=["Revenue", "Revenue Plan", "Sales", "Sales Plan", "Total Backlog", "Missing Revenues"],
            filters=filters,
        )
    )
    eur = data.aggregate(
        AggregateRequest(
            metrics=["Revenue Restated", "Revenue Prior Year", "Sales Restated", "Sales Prior Year"],
            filters=filters,
        )
    )
    return {
        "k$": max((abs(v) for v in usd.total.values() if v is not None), default=0.0),
        "k€": max((abs(v) for v in eur.total.values() if v is not None), default=0.0),
    }  # fmt: skip


def perimeter_bounds(plan: Plan, data: DataAccess | None) -> dict[str, float]:
    """The data's own range per money unit (k$ / k€): the largest absolute total of the perimeter OR of the whole
    close, whichever is bigger (R6 P8: a client with 20 k$ of Missing Rev and no Revenue has a perimeter range of 0,
    and its true 20,00 k$ was rejected as «implausible»; nothing can exceed the close itself). {} when it cannot be
    computed."""
    if data is None:
        return {}
    try:
        whole, own = _money_totals({}, data), _money_totals(plan.perimeter.filters, data)
    except DataError:
        return {}
    return {u: max(whole[u], own[u]) for u in whole}


def engine_values(plan: Plan, data: DataAccess | None) -> set[float]:
    """Display magnitudes (fractions x100, as printed in % / pp) of the engine's OWN value for each metric the plan
    asks, in the plan's perimeter. A figure that IS one of them exists in the data (Grifols B2B 22x = 2.221,14 %
    is true, not an artefact); the plausibility bound is for figures the engine did not produce. GILC is excluded:
    its significance is decided by the engine (gilc_max_abs / gilc_min_py), never by this exemption."""
    if data is None or not plan.metrics:
        return set()
    out: set[float] = set()
    for m in plan.metrics:
        if "GILC" in m:
            continue
        try:
            total = data.aggregate(AggregateRequest(metrics=[m], filters=plan.perimeter.filters)).total
        except DataError:
            continue
        v = total.get(m)
        if isinstance(v, int | float):
            out |= {abs(float(v)), abs(float(v)) * 100.0}
    return out


def _is_engine_value(v: float, own: set[float] | None) -> bool:
    return any(abs(v - o) <= max(0.0051, 0.0006 * o) for o in own or ())


def magnitude_reasons(
    answer_md: str, bounds: dict[str, float] | None = None, own: set[float] | None = None
) -> list[str]:
    bad: list[str] = []
    for m in _FIG.finditer(V.prose_for_numbers(answer_md)):
        v, unit = _value(m.group("num")), m.group("unit")
        if v is None:
            continue
        limit = {"pp": MAX_PP, "%": MAX_PCT}.get(unit) or (bounds or {}).get(unit)
        if limit and v > limit * (1.0001 if unit in ("k$", "k€") else 1.0) and not _is_engine_value(v, own):
            bad.append(f"{m.group('num')} {unit}")
    return (
        [f"cifra implausible para su unidad (base diminuta o error del motor): {', '.join(bad[:4])}"]
        if bad
        else []
    )


def _value_leaves(node: Any) -> list[dict[str, Any]]:
    """Every {value, unit, display} object inside a component (KPI card, table cells, deltas), at any depth."""
    out: list[dict[str, Any]] = []
    if isinstance(node, dict):
        if {"value", "unit", "display"} <= node.keys():
            out.append(node)
        for k, v in node.items():
            if k not in ("source", "subtitle"):
                out += _value_leaves(v)
    elif isinstance(node, list):
        for v in node:
            out += _value_leaves(v)
    return out


def component_magnitude_reasons(
    components: Sequence[dict[str, Any]] | None,
    bounds: dict[str, float] | None = None,
    own: set[float] | None = None,
) -> list[str]:
    """(a) on component VALUES, not only on the prose: a KPI card showed «30.045.860,62 %» under a correct text (CT-18)."""
    bad: list[str] = []
    for c in components or []:
        if c.get("type") == "chart":
            continue
        for leaf in _value_leaves(c):
            v, unit = leaf.get("value"), leaf.get("unit")
            if not isinstance(v, int | float):
                continue
            limit = {"pp": MAX_PP, "%": MAX_PCT}.get(unit) or (bounds or {}).get(unit)
            if (
                limit
                and abs(v) > limit * (1.0001 if unit in ("k$", "k€") else 1.0)
                and not _is_engine_value(abs(v), own)
            ):
                bad.append(f"{leaf.get('display')}")
    return (
        [
            f"cifra implausible para su unidad en un componente (base diminuta o error del motor): {', '.join(dict.fromkeys(bad))[:160]}"
        ]
        if bad
        else []
    )


# ---------------------------------------------------------------- (c) metric, (d) routing
def plan_reasons(question: str, plan: Plan, has_history: bool) -> list[str]:
    reasons: list[str] = []
    if plan.intent in ("sin_fuente", "fuera_de_alcance"):
        if R.is_action_question(question):
            reasons.append(
                "pregunta de acción respondida como fuera de alcance / sin fuente (debe ser `acciones`)"
            )
        if has_history and _is_lfy_follow_up(question):
            reasons.append(
                "«¿y el año pasado?» respondido como otro periodo (debe ser la comparación vs LFY)"
            )
        if plan.intent == "sin_fuente" and R.current_period_only(question):
            reasons.append(
                "«este mes» es el cierre cargado (Sep FY27): respondido como «otro periodo» (sin dato)"
            )
        if G.is_lfy_comparison(question) and plan.intent == "sin_fuente":
            reasons.append(
                "«vs el año pasado» respondido como otro periodo (es la comparación vs LFY del cierre)"
            )
        return reasons
    if plan.intent in ("acciones", "causas", "alertas", "calidad", "definicion") or not plan.metrics:
        return reasons
    if R.is_why_gap_question(question) and plan.intent in (
        "valor",
        "comparacion",
        "ranking_desviacion",
        "detalle",
        "composicion",
    ):
        reasons.append(
            f"una pregunta «por qué» sobre una desviación se responde con la descomposición (puente / causas), no con `{plan.intent}`"
        )
    asked = R.question_families(question)
    if plan.follow_up_of == "exclusión de clientes" and plan.metrics:
        asked = set()  # «quitando los clientes de menos de 100 k$ de revenue»: the metric named is the clients' cut, not the answer's
    if (
        G.is_lfy_comparison(question)
        and not _is_lfy_follow_up(question)
        and not R.names_margin(question)
        and not (asked & {"b2b", "backlog", "missing"})
    ):
        asked = {"revenue", "sales"}
    got = R.plan_families(plan.metrics)
    if asked and got and not (asked & got):
        reasons.append(
            f"la métrica del plan ({', '.join(plan.metrics[:3])}) no es la que pide la pregunta ({', '.join(sorted(asked))})"
        )
    return reasons


def sin_fuente_client_reasons(plan: Plan, data: Any) -> list[str]:
    """(d) «Sin fuente» whose topic is a CLIENT of the close is a false denial: the client has figures (qset S266)."""
    topic = (plan.topic or "").strip()
    if plan.intent != "sin_fuente" or not topic or data is None or topic.casefold() == "otros periodos":
        return []
    try:
        got = data.canonical_filters({CLIENT_DIM: topic})
    except Exception:  # noqa: BLE001  (an unknown name is the honest «no encuentro»)
        return []
    return [f"«sin fuente» sobre «{topic}», que es un cliente del cierre con cifras"] if got else []


def _is_lfy_follow_up(question: str) -> bool:
    from app.agents.consulta.v2.followup import _LFY_FU

    return bool(_LFY_FU.match(question or ""))


# ---------------------------------------------------------------- (b) completeness, (e) claims
def _key_token(label: str) -> str:
    words = [
        w for w in re.findall(r"[a-z0-9&]+", fold(_strip_accents(label))) if w not in _GENERIC and len(w) > 1
    ]
    return max(words, key=len) if words else fold(_strip_accents(label))


def _strip_accents(s: str) -> str:
    import unicodedata

    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def _names(answer_md: str, label: str) -> bool:
    return _key_token(label) in fold(_strip_accents(V.prose_for_numbers(answer_md)))


def condition_plan(question: str, plan: Plan) -> Plan | None:
    """The ranking plan that evaluates the question's own condition (independent of the plan the planner wrote)."""
    if plan.versus:  # two named perimeters: no ranking to complete («sobre plan» there is a preposition)
        return None
    cond = plan.condition or R.parse_condition(question)
    if cond is None:
        return None
    dim = (plan.group_by or [R.rank_dimension(question) or CLIENT_DIM])[0]
    top_n = bool(
        plan.condition is not None and plan.n and plan.order in ("asc", "desc")
    )  # «los 3 mayores de esos»
    return plan.model_copy(update={
        "intent": "ranking_desviacion", "metrics": [cond.metric], "group_by": [dim], "condition": cond,
        "order": plan.order if top_n else "asc" if cond.op in ("<", "<=") else "desc", "n": plan.n if top_n else None,
    })  # fmt: skip


def completeness_reasons(question: str, plan: Plan, answer_md: str, data: DataAccess) -> list[str]:
    cplan = condition_plan(question, plan)
    if cplan is None or data is None:
        return []
    try:
        finding = next(f for f in analyze(gather(cplan, data)) if f.kind == "ranking")
    except (DataError, StopIteration):
        return []
    matched, cap = finding.data.get("matched", []), int(finding.data.get("cap") or 15)
    required = matched[:cap]
    missing = [lab for lab in required if not _names(answer_md, lab)]
    reasons = []
    if missing:
        reasons.append(
            f"la respuesta omite {len(missing)} de {len(required)} filas que cumplen la condición del motor: {', '.join(missing[:5])}"
        )
    if required and not any(_count_stated(answer_md, len(matched))):
        reasons.append(f"la respuesta no da el recuento total del motor ({len(matched)})")
    return reasons


def _count_stated(answer_md: str, n: int) -> list[bool]:
    return [str(n) in re.findall(r"(?<![\d.,])\d+(?![\d.,])", V.prose_for_numbers(answer_md))]


def claim_reasons(question: str, plan: Plan, answer_md: str, data: DataAccess) -> list[str]:
    if plan.intent not in ("comparacion", "ranking_desviacion") or not plan.metrics or plan.order == "abs":
        return []
    if plan.condition is not None or R.parse_condition(question) is not None:
        return []
    high, low = _HIGH.search(answer_md), _LOW.search(answer_md)
    if not (high or low):
        return []
    try:
        req = request_for(plan.model_copy(update={"n": None}))
        if req is None or not req.group_by:
            return []
        res = data.aggregate(
            req.model_copy(update={"limit": None, "order": "desc", "order_by": plan.metrics[0]})
        )
    except DataError:
        return []
    dim, m = req.group_by[0], plan.metrics[0]
    rows = [r for r in res.rows if r.values.get(m) is not None and not is_small_accounts(r.group[dim])
            and is_material(r, [m])]  # fmt: skip
    if len(rows) < 2:
        return []
    hi, lo = rows[0].group[dim] or "", rows[-1].group[dim] or ""
    out = []
    if high and _key_token(high.group("lab")) != _key_token(hi) and not _names_same(high.group("lab"), hi):
        out.append(f"«{high.group('lab')}» se presenta como el mayor de {m}, pero el motor da {hi}")
    if low and _key_token(low.group("lab")) != _key_token(lo) and not _names_same(low.group("lab"), lo):
        out.append(f"«{low.group('lab')}» se presenta como el menor de {m}, pero el motor da {lo}")
    return out


def _names_same(a: str, b: str) -> bool:
    return fold(_strip_accents(a)) in fold(_strip_accents(b)) or fold(_strip_accents(b)) in fold(
        _strip_accents(a)
    )


# ---------------------------------------------------------------- (f) requested metrics, truncation
_FAMILY_RX = {
    "revenue": re.compile(r"\brevenue\b|\bingresos\b|\brev\b", re.I),
    "sales": re.compile(r"\bsales\b|\bventas\b|contrataci[oó]n", re.I),
    "margin": re.compile(r"\bcci\b|cci\s*%|\bmargen\b|contract ci", re.I),
    "b2b": re.compile(r"\bb2b\b|book[- ]to[- ]bill", re.I),
    "backlog": re.compile(r"backlog", re.I),
    "missing": re.compile(r"missing", re.I),
}
_DECLINES = re.compile(
    r"no\s+(?:viene|puedo|tengo|dispongo|hay)|sin\s+(?:dato|fuente)|no\s+est[aá]\s+(?:en|disponible)", re.I
)
_SKIP_INTENTS = ("acciones", "causas", "alertas", "calidad", "definicion", "sin_fuente", "fuera_de_alcance")


def _component_text(components: Sequence[dict[str, Any]] | None) -> str:
    """Titles, column / series names and labels of the components: where a metric can be shown without the prose."""
    bits: list[str] = []
    for c in components or []:
        bits += [str(c.get("title") or ""), str(c.get("label") or "")]
        bits += [f"{k.get('key', '')} {k.get('label', '')}" for k in c.get("columns") or []]
        bits += [str(s.get("name") or "") for s in c.get("series") or []]
    return " ".join(bits)


def requested_metric_reasons(
    question: str, plan: Plan, answer_md: str, components: Sequence[dict[str, Any]] | None = None
) -> list[str]:
    """Every metric family the question names (>= 2) must be in the plan, shown, and not declined."""
    if plan.intent in _SKIP_INTENTS or not plan.metrics or plan.condition is not None:
        return []  # a threshold plan is driven by its condition: «solo con Revenue relevante» qualifies the base, not a metric
    asked = [R.metric_family(m) or m for m in G.requested_metrics(question)]
    asked = list(dict.fromkeys(asked))
    if len(asked) < 2:
        return []
    prose = V.prose_for_numbers(answer_md)
    shown = f"{prose} {_component_text(components)}"
    got = R.plan_families(plan.metrics)
    out: list[str] = []
    for fam in asked:
        rx = _FAMILY_RX.get(fam)
        if rx is None:
            continue
        if fam not in got:
            out.append(f"la pregunta pide {fam} y el plan no lo incluye ({', '.join(plan.metrics[:4])})")
        elif not rx.search(shown):
            out.append(f"la respuesta no muestra {fam}, que la pregunta pide")
        elif any(rx.search(sent) and _DECLINES.search(sent) for sent in re.split(r"(?<=[.!?])\s+|\n", prose)):
            out.append(f"la respuesta dice que no tiene {fam}, que el motor sí calcula")
    return out


def truncation_reasons(
    plan: Plan, components: Sequence[dict[str, Any]] | None, answer_md: str = ""
) -> list[str]:
    """A table with fewer rows than groups, when the user set no top-N, drops groups silently. A cut the answer SAYS
    («Se listan 20 de 115 grupos») is not silent (qset S057, M29)."""
    if plan.n is not None or plan.intent not in ("detalle", "comparacion"):
        return []
    prose = V.prose_for_numbers(answer_md)
    out = []
    for c in components or []:
        if c.get("type") == "table" and len(c.get("rows") or []) < int(c.get("rows_total") or 0):
            if re.search(rf"Se\s+listan\s+{len(c['rows'])}\s+de\s+[\d.]+\s+grupos", prose):
                continue
            out.append(
                f"la tabla muestra {len(c['rows'])} de {c['rows_total']} grupos y la pregunta no pidió un top-N"
            )
    return out


# ---------------------------------------------------------------- (g) capability denials
_DENIAL = re.compile(
    r"\b(?:no\s+(?:trae|traen|incluye|incluyen|tiene|tengo|dispongo|puedo|hay|viene|desglosa|calcula|aparece)"
    r"|solo\s+(?:trae|traen|hay|tengo|incluye|puedo)|sin\s+(?:dato|datos|fuente)|no\s+est[aá]\s+(?:en|disponible)"
    r"|ning[uú]n[a]?\s+(?:cifra|dato|valor)|no\s+(?:la|lo)\s+(?:indico|doy|cito))\b",
    re.I,
)
_CAPABILITY = re.compile(
    r"recuento|n[uú]mero\s+de\s+(?:clientes|cuentas)|cu[aá]nt[oa]s|por\s+(?:cliente|cuenta|grupo)s?\b|desglos\w+"
    r"|lista\s+completa|listado|meses\s+de\s+backlog|cociente|los\s+(?:\d+|cinco|tres|diez)\s+mayores|ranking"
    r"|margen\s+(?:en\s+%\s+)?por|\bmeses\b|\bumbral(?:es)?\b",
    re.I,
)
_LEGIT_DENIAL = re.compile(
    r"otros?\s+(?:periodos?|meses)|meses\s+anteriores|solo\s+est[aá]\s+cargado|no\s+significativo|pipeline|forecast|headcount|plantilla|talento"
    r"|utilizaci[oó]n|nombre|l[ií]der|no\s+(?:hay|tiene)\s+(?:ning[uú]n\s+)?(?:cliente|missing|dato\s+de\s+un)",
    re.I,
)


def denial_reasons(question: str, plan: Plan, answer_md: str) -> list[str]:
    """(g) An answer to a data question that says the package «no trae» / «sin fuente» about something the engine
    computes (a count, a threshold, a per-group metric, a ranking) is rejected: the catalog can answer it (CT-11,
    CT-14, MM-04, MM-10, RS-18, TC-08, MT-23, CL-19). The decline must be one the catalog backs (another period, a
    topic outside Book1, a leader's name), never a limitation invented by the writer."""
    if (plan.intent not in DATA_INTENTS and plan.intent != "alertas") or not plan.metrics:
        return []
    out: list[str] = []
    for sent in re.split(r"(?<=[.!?])\s+|\n", V.prose_for_numbers(answer_md)):
        if _DENIAL.search(sent) and _CAPABILITY.search(sent) and not _LEGIT_DENIAL.search(sent):
            out.append(
                f"la respuesta declara que el paquete no trae algo que el motor sí calcula: «{sent.strip()[:140]}»"
            )
    return out[:2]


def derive_reasons(
    question: str, plan: Plan, answer_md: str, history: Sequence[Any] | None = None
) -> list[str]:
    """(g) A figure the engine DERIVES (months of backlog = backlog / Revenue of the month) is asked for in the question
    («meses de backlog») or by a follow-up on a backlog answer («¿en meses?»): the plan must carry the derive and the answer
    must show it (qset M09.T3, M19.T3, M36.T3: «ninguna cifra de meses», or the backlog and the Revenue side by side)."""
    if plan.intent not in DATA_INTENTS or not plan.metrics:
        return []
    asked = R.wants_backlog_months(question) or (bool(history) and R.is_months_follow_up(question))
    if asked and plan.derive != "backlog_meses":
        return [
            "la pregunta pide los meses de backlog (backlog / Revenue del mes, que el motor deriva) y el plan no los calcula"
        ]
    if plan.derive == "backlog_meses" and not re.search(r"\bmeses\b", V.prose_for_numbers(answer_md), re.I):
        return ["el plan deriva los meses de backlog y la respuesta no los muestra"]
    return []


def severity_reasons(question: str, plan: Plan, answer_md: str) -> list[str]:
    """(c) «solo las de severidad ALERTA»: the plan carries the band and the answer lists no alert of the other one."""
    if plan.intent != "alertas":
        return []
    want = R.severity_in(question)
    if want and plan.severity != want:
        return [f"la pregunta restringe las alertas a la severidad {want} y el plan no lo hace"]
    other = {"ALERTA": "REVISAR", "REVISAR": "ALERTA"}.get(plan.severity or "")
    if other and re.search(rf"\b{other}\s*·", V.prose_for_numbers(answer_md)):
        return [f"se pidieron solo las alertas {plan.severity} y la respuesta lista alertas {other}"]
    return []


# ---------------------------------------------------------------- (m) misleading conclusions
_COVER_CLAIM = re.compile(
    r"\bsupera\w*|\bcubre\w*|\bcubierto\b|holgura|de\s+sobra|\bexcede\w*|\bsuficiente\b", re.I
)
_COVER_DECLINE = re.compile(
    r"no\s+(?:puedo|se\s+puede|es\s+posible)|solo\s+trae\s+el\s+plan\s+del\s+mes|no\s+hay\s+plan\s+anual|no\s+(?:es|son)\s+comparable",
    re.I,
)
_DENY_EXISTENCE = re.compile(
    r"\bno\s+hay\s+(?:ninguna|alertas?)|\bninguna\s+(?:alerta|de)\b|\bno\s+existe|\bno\s+aparece|\bno\s+tiene\s+ninguna",
    re.I,
)


def conclusion_reasons(
    question: str, plan: Plan, answer_md: str, findings: Sequence[Any] | None
) -> list[str]:
    """(m) Conclusions the figures do not support (qset S253, S172, S146): each is a known trap of the close."""
    from app.agents.consulta.v2.deterministic import asks_backlog_covers_plan

    out: list[str] = []
    prose = V.prose_for_numbers(answer_md)
    fs = list(findings or [])
    if any(f.data.get("no_bd_plan") for f in fs) and not re.search(
        r"sin\s+plan\s+de\s+bd|no\s+hay\s+plan\s+de\s+bd", prose, re.I
    ):
        out.append("BD Plan vale 0: BD B/(W) Plan = 0,00 no es «sin desviación», es «sin plan de BD»")
    if (
        plan.intent == "valor"
        and asks_backlog_covers_plan(question)
        and any("Backlog" in m for m in plan.metrics)
        and _COVER_CLAIM.search(prose)
        and not _COVER_DECLINE.search(prose)
    ):
        out.append(
            "el backlog del año (Current FY Backlog) no se compara con el plan del mes (Revenue Plan Sep FY27): "
            "«supera / cubre» no es una cobertura; el extracto no trae el plan anual"
        )
    if plan.intent == "alertas" and any(f.kind == "alert_summary" and f.data.get("controls") for f in fs):
        for sent in re.split(r"(?<=[.!?])\s+|\n", prose):
            if re.search(r"coheren|control|reconcili", sent, re.I) and _DENY_EXISTENCE.search(sent):
                out.append(
                    f"la respuesta niega una alerta de control / coherencia que el motor lista: «{sent.strip()[:120]}»"
                )
                break
    return out


# ---------------------------------------------------------------- (h) follow-up fidelity
_GROUPED = ("comparacion", "ranking_desviacion", "composicion", "detalle", "puente_desviacion")
_SAME_DIM = (
    {"Cluster", "MM-Cluster"},
)  # the same business word in two hierarchies (K-059): either is «present»


def _dim_present(dim: str, group_by: list[str] | None) -> bool:
    got = set(group_by or [])
    return dim in got or any(dim in pair and got & pair for pair in _SAME_DIM)


def followup_reasons(question: str, plan: Plan, history: Sequence[Any] | None) -> list[str]:
    """(h) A follow-up keeps the previous metric(s) unless the question names another, carries the dimension it names
    («¿y por cliente?» -> group_by has the client) and never answers a «sin las pequeñas cuentas» without the bridge
    that separates them (CL-13, RS-13, CT-25, CG-29, MM-19, MT-23)."""
    from app.agents.consulta.v2 import followup as FU

    prev = FU.prev_plan_of(history)
    if prev is None or plan.intent in (
        "sin_fuente",
        "fuera_de_alcance",
        "definicion",
        "calidad",
        "alertas",
        "acciones",
    ):
        return []
    if prev.intent == "alertas" and re.search(
        r"\bm[aá]s\s+grave|\bgravedad\b|\bseveridad\b|\bm[aá]s\s+cr[ií]tic", question or "", re.I
    ):
        return [
            "una pregunta de gravedad tras una respuesta de alertas se contesta con las alertas, no con una comparación de métricas"
        ]
    if not FU.is_follow_up_question(question):
        return []
    out: list[str] = []
    if FU._SMALL_ACCOUNTS.match(question):
        client_ranking = (
            prev.intent in _GROUPED
            and plan.intent in _GROUPED
            and CLIENT_DIM in (prev.group_by or [])
            and CLIENT_DIM in (plan.group_by or [])
        )
        if (
            plan.intent != "puente_desviacion"
            and not client_ranking
            and not FU.small_accounts_keeps_metric(prev)
        ):  # clients never counted the bucket: same ranking
            out.append(
                "«sin las pequeñas cuentas» se responde con la descomposición (pequeñas cuentas + rendimiento) del mismo perímetro"
            )
        if FU.small_accounts_keeps_metric(prev) and plan.intent == "puente_desviacion":
            out.append(
                f"«sin las pequeñas cuentas» tras {', '.join(prev.metrics[:2])} mantiene esa métrica; el puente es la desviación vs plan, otra métrica"
            )
        return out
    named = G.metrics_in_question(question)
    skip = bool(FU._LFY_FU.match(question) or FU._WHY.match(question)) or plan.intent == "causas"
    if not named and not skip and prev.metrics and plan.metrics:
        if not (R.plan_families(plan.metrics) & R.plan_families(prev.metrics)):
            out.append(
                f"el seguimiento cambia de métrica ({', '.join(plan.metrics[:3])}) sin que la pregunta la nombre; el turno anterior era {', '.join(prev.metrics[:3])}"
            )
    dim = CLIENT_DIM if FU._CLIENTS.match(question) else G.infer_group_by(question)
    if dim and plan.intent in (*_GROUPED, "valor") and not _dim_present(dim, plan.group_by):
        out.append(
            f"la pregunta pide el desglose por {dim} y el plan agrupa por {', '.join(plan.group_by or ['(nada)'])}"
        )
    out += _sibling_drop_reasons(question, plan, prev)
    return out


def _sibling_drop_reasons(question: str, plan: Plan, prev: Plan) -> list[str]:
    """(h) «¿y ELE?» after «¿y solo Accenture Edge?» changes one filter of the previous perimeter; the others stay unless
    the question says to leave them. Dropping one silently answers another perimeter (bank MM-18, R6: all of ELE, not
    ELE within MM-PRD)."""
    from app.agents.consulta.v2 import followup as FU

    if not FU._SWAP.match(question or "") or plan.perimeter.block or prev.perimeter.block:
        return []
    before, after = prev.perimeter.filters or {}, plan.perimeter.filters or {}
    changed = [d for d in before if d in after and after[d] != before[d]]
    dropped = [d for d in before if d not in after]
    entity = ("Sub-Ind", "Master Client Level 1 Name")  # a named entity is both a Sub-Ind and a client: the new one replaces both
    if changed and all(d in entity for d in changed + dropped) and (set(after) & set(entity)):
        dropped = []
    if (
        changed
        and dropped
        and not re.search(r"\b(?:todo|toda|total|en\s+general|sin\s+filtro|solo)\b", question, re.I)
    ):
        return [
            f"el seguimiento cambia {', '.join(changed)} y deja de filtrar {', '.join(dropped)}, que la pregunta no quita"
        ]
    return []


def zero_ranking_reasons(plan: Plan, data: DataAccess | None) -> list[str]:
    """(h) A ranking whose shown rows are all 0,00 while its perimeter total is not is inconsistent (CT-25: five zeros
    under «el Missing Rev de la cartera suma 477,20 k$»): the order or the perimeter is wrong."""
    if data is None or plan.intent != "ranking_desviacion" or plan.condition is not None or not plan.metrics:
        return []
    try:
        req = request_for(plan)
        if req is None or not req.group_by:
            return []
        res = data.aggregate(req.model_copy(update={"limit": None}))
    except DataError:
        return []
    m = plan.metrics[0]
    shown = [
        r for r in res.rows if r.values.get(m) is not None and not is_small_accounts(r.group[req.group_by[0]])
    ]
    shown = shown[: plan.n or 5]
    total = res.total.get(m)
    if (
        shown
        and total is not None
        and abs(total) >= 0.005
        and all(abs(r.values[m] or 0.0) < 0.005 for r in shown)
    ):
        return [
            f"el ranking muestra {len(shown)} filas a 0,00 mientras el total del perímetro no es 0: orden o perímetro erróneos"
        ]
    return []


_SMALL_LABELS = ("0", "pequeñas cuentas (sin cliente)", "not assigned")
_EMPTY_LIST = re.compile(r"\(0\s+(?:grupos|clientes|filas)\b|0\s+grupos\s*;", re.I)


def small_perimeter_reasons(question: str, plan: Plan, answer_md: str) -> list[str]:
    """(i) «sin pequeñas cuentas» never includes the bucket as a filter, and a listing over an EMPTY perimeter («0 grupos»,
    totals 0,00) is no answer: the filters contradict themselves (qset S190: client «0» AND «sin pequeñas cuentas»)."""
    if plan.intent not in DATA_INTENTS or not plan.metrics:
        return []
    out: list[str] = []
    if R.excludes_small_accounts(question) and not R.asks_small_share_of_gap(question):
        for k, v in plan.perimeter.filters.items():
            vals = [str(x).strip().casefold() for x in (v if isinstance(v, list) else [v])]
            if vals and all(x in _SMALL_LABELS for x in vals):
                out.append(
                    f"la pregunta excluye las pequeñas cuentas y el perímetro las incluye ({k} = {', '.join(vals)})"
                )
    if _EMPTY_LIST.search(V.prose_for_numbers(answer_md)) and plan.intent in (
        "detalle",
        "comparacion",
        "ranking_desviacion",
        "composicion",
    ):
        out.append("el perímetro del plan no tiene ninguna fila: una lista vacía presentada como resultado")
    return out


def asked_figure_reasons(
    question: str, plan: Plan, answer_md: str, components: Sequence[dict[str, Any]] | None
) -> list[str]:
    """(f) Every METRIC of the plan the question names is shown: a KPI card / table / figure of that metric. An answer made of
    one deterministic sentence about another metric («sin plan de BD») hid BD and BD% Rev (qset S200)."""
    if plan.intent not in ("valor", "detalle") or not plan.metrics or plan.intent in _SKIP_INTENTS:
        return []
    named = [m for m in plan.metrics if m in ("Business Development", "BD% Rev")]
    if not named or not re.search(r"\bbd\b|business\s+development", question or "", re.I):
        return []
    shown = f"{V.prose_for_numbers(answer_md)} {_component_text(components)} {' '.join(str(c.get('label') or '') for c in components or [])}"
    miss = (
        []
        if re.search(r"\bBD\b|business\s+development", shown, re.I)
        and not re.search(r"sin\s+plan\s+de\s+bd", shown, re.I)
        else named
    )
    return (
        [f"la pregunta pide {', '.join(miss)} y la respuesta no muestra ninguna cifra de BD"] if miss else []
    )


_NO_MISSING = re.compile(
    r"\b(?:no\s+(?:trae|traen|hay|tiene|incluye|aparece|existe)|sin)\b[^.\n]{0,60}missing\s*rev", re.I
)


def existence_denial_reasons(plan: Plan, answer_md: str, data: DataAccess | None) -> list[str]:
    """(g) «El cierre no trae Missing Rev para este perímetro» is checked against the engine: when the perimeter has Missing
    Revenues, the sentence is false (qset S129: Top Client has 587,11 k$)."""
    if data is None or plan.intent not in (*DATA_INTENTS, "acciones", "alertas"):
        return []
    if not _NO_MISSING.search(V.prose_for_numbers(answer_md)):
        return []
    try:
        res = data.aggregate(AggregateRequest(metrics=["Missing Revenues"], filters=plan.perimeter.filters))
    except DataError:
        return []
    v = res.total.get("Missing Revenues")
    if (
        v is not None
        and abs(v) >= 0.005
        and not (plan.metrics and any("Missing" in m for m in plan.metrics) and v == 0)
    ):
        return [
            f"la respuesta niega el Missing Rev del perímetro y el motor da {v:,.2f} k$".replace(",", "#")
            .replace(".", ",")
            .replace("#", ".")
        ]
    return []


# ---------------------------------------------------------------- (k) explanation reconciliation, composition coverage
def reconciliation_reasons(
    plan: Plan, answer_md: str, findings: Sequence[Any] | None, evidence: Any | None
) -> list[str]:
    """(k) A «¿por qué?» answer about a total gap must carry the parts that add up to it: the small-accounts split
    (and its share when it is the majority, as the lens so-what line does) and the rest of the groups. CG-10 listed 15
    clients and never said that 94,41 % of −5.372,28 k$ is the small-accounts plan."""
    if plan.intent != "puente_desviacion" or not findings or evidence is None:
        return []
    gap = next((f for f in findings if f.kind == "gap_decomposition"), None)
    if gap is None:
        return []
    facts = evidence.by_id()
    prose = V.prose_for_numbers(answer_md)
    by_prefix = {k: next((facts[i] for i in gap.facts if i in facts and facts[i].path.startswith(f"derivado | {k}|")), None)
                 for k in ("small", "small_share", "rest")}  # fmt: skip
    out: list[str] = []
    small, share, rest = by_prefix["small"], by_prefix["small_share"], by_prefix["rest"]
    if small is not None and small.display not in prose:
        out.append(
            f"la explicación de la desviación no nombra la parte de pequeñas cuentas ({small.display})"
        )
    if share is not None and (share.value or 0) >= 50 and share.display not in prose:
        out.append(
            f"las pequeñas cuentas explican el {share.display} de la desviación y la respuesta no lo dice"
        )
    if rest is not None and rest.display not in prose:
        out.append(
            f"los principales grupos no cuadran con la desviación sin el resto de grupos ({rest.display})"
        )
    return out


def coverage_reasons(
    plan: Plan, answer_md: str, components: Sequence[dict[str, Any]] | None, findings: Sequence[Any] | None
) -> list[str]:
    """(k) A composition / comparison the user asked for without a top-N must name every group it lists (up to the cap),
    in the prose or in a table component: «El resto, 6 grupos, suma 14,61 %» is a truncated answer (CG-13, CL-08)."""
    if plan.n is not None or plan.intent not in ("composicion", "comparacion") or not findings:
        return []
    labels: list[str] = []
    for f in findings:
        if f.kind == "composition":
            labels = [g["label"] for g in f.data.get("groups") or []]
        elif f.kind == "comparison" and f.data.get("role") != "spread":
            labels = [p["label"] for p in f.data.get("points") or []] or labels
    if not labels:
        return []
    table_rows = " ".join(
        str(r.get("label") or "")
        for c in components or []
        if c.get("type") == "table"
        for r in c.get("rows") or []
    )
    shown = f"{V.prose_for_numbers(answer_md)} {table_rows}"
    missing = [lab for lab in labels if _key_token(lab) not in fold(_strip_accents(shown))]
    return (
        [f"la respuesta no nombra {len(missing)} de {len(labels)} grupos: {', '.join(missing[:4])}"]
        if missing
        else []
    )


# ---------------------------------------------------------------- (j) metric identity inside a family
def identity_reasons(question: str, plan: Plan, answer_md: str) -> list[str]:
    """(j) `question_families` ∩ `plan_families` only compares FAMILIES: «backlog del año en curso» answered with Total
    Backlog, «margen» answered with the Contract CI amount, «en euros» answered with Restated passed it. The
    qualifiers of the question (año en curso / próximo año / total, rate vs amount, currency) must be in the plan."""
    if plan.intent not in DATA_INTENTS or not plan.metrics:
        return []
    q, ms = question or "", plan.metrics
    out: list[str] = []
    fam = R.question_families(q)
    if "backlog" in fam and R.plan_families(ms) & {"backlog"}:
        if R._CURRENT_FY.search(q) and not {"Current FY Backlog", *R.BACKLOG_QUARTERS} & set(
            ms
        ):  # the quarters ARE the current FY
            out.append(
                "«del año en curso» es Current FY Backlog; el plan responde con "
                + ", ".join(m for m in ms if "Backlog" in m)
            )
        elif R._NEXT_FY.search(q) and "Next FY Backlog" not in ms:
            out.append(
                "«próximo año» es Next FY Backlog; el plan responde con "
                + ", ".join(m for m in ms if "Backlog" in m)
            )
        elif (
            R._TOTAL_WORD.search(q)
            and not R._CURRENT_FY.search(q)
            and "Total Backlog" not in ms
            and not R.wants_backlog_months(q)
        ):
            out.append(
                "«backlog total» es Total Backlog; el plan responde con "
                + ", ".join(m for m in ms if "Backlog" in m)
            )
        elif (
            R.wants_backlog_months(q)
            and R._TOTAL_WORD.search(q)
            and "Total Backlog" not in ms
            and not R._CURRENT_FY.search(q)
        ):
            out.append("«backlog en total» pide Total Backlog además de los meses de cobertura")
    if (
        "margin" in fam
        and re.search(r"\bmargen\b|\bmargin\b", q, re.I)
        and not R._AMOUNT_CUE.search(q)
        and "Contract CI" in ms
        and not any(m.startswith("CCI%") for m in ms)
    ):
        out.append("«margen» es el ratio CCI%; el plan responde solo con el importe Contract CI")
    if R.is_attainment(q) and (
        not any(m.endswith("vs Plan %") or "B/(W) Plan" in m for m in ms)
        or ("margin" not in fam and R.plan_families(ms) == {"margin"})
    ):
        out.append(
            "«cumplimiento del plan» pide la desviación de Revenue / Sales vs plan (y su %); el plan trae "
            + ", ".join(ms[:3])
        )
    if (
        re.search(r"\bgilc\b", q, re.I)
        and not re.search(r"\bqu[eé]\s+(?:es|son|significa)", q, re.I)
        and not any("GILC" in m for m in ms)
    ):
        out.append(
            "la pregunta pide el GILC (tasa vs año pasado) y el plan responde con " + ", ".join(ms[:3])
        )
    if (
        R._BD_OVER_REV.search(q)
        and re.search(r"business\s+development|\bbd\b", q, re.I)
        and "BD% Rev" not in ms
    ):
        out.append("«Business Development sobre Revenue» es BD% Rev, calculado por el motor")
    if R.wants_euros(q) and not re.search(r"conversi|convert", answer_md, re.I):
        out.append(
            "una petición «en euros» debe decir que no hay conversión (k$ es la moneda global; Restated es otra base)"
        )
    return out


# ---------------------------------------------------------------- (i) perimeter provenance
def _with_history_filters(
    carried: dict[str, Any] | None, history: Sequence[Any] | None
) -> dict[str, Any] | None:
    """The perimeter the conversation carried: the previous plan's filters plus every (dimension, value) the last turns
    named, so a follow-up over several earlier answers (three clients -> «ordénalos») keeps their provenance."""
    from app.agents.consulta.v2 import followup as FU

    merged: dict[str, list[str]] = {}
    for item in list(history or [])[-6:]:
        p = FU.prev_plan_of([item])
        sources = [p.perimeter.filters, *(s.filters for s in p.versus or [])] if p is not None else []
        for filt in sources:  # the sides of a pair / block ranking are named perimeters of the conversation too
            for k, v in filt.items():
                for x in v if isinstance(v, list) else [v]:
                    if x not in merged.setdefault(k, []):
                        merged[k].append(x)
    for k, v in (carried or {}).items():
        for x in v if isinstance(v, list) else [v]:
            if x not in merged.setdefault(k, []):
                merged[k].append(x)
    return merged or carried


def perimeter_reasons(
    question: str,
    plan: Plan,
    history: Sequence[Any] | None,
    data: Any = None,
    carried: dict[str, Any] | None = None,
    prev_groups: Sequence[str] = (),
    prev_plan: Plan | None = None,
    answer_md: str | None = None,
    components: Sequence[dict[str, Any]] | None = None,
) -> list[str]:
    """(i) Every filter of the plan must be traceable to the question, the previous plan or a product default
    (AD-19: Sub-CG = Top Client from «top 3 clientes»; CL-07: Segment = MM-PRD never named; CT-25: Portfolio = PTF.JMP
    taken from a table row). Two countries compared («Spain frente a Portugal») are ONE dimension, Country/ Location,
    never Sub-CG PORTUGAL for one of them (CT-12)."""
    from app.agents.consulta.v2 import followup as FU
    from app.agents.consulta.v2 import perimeter as P

    if plan.intent not in DATA_INTENTS:
        return []
    prev = (
        FU.prev_plan_of(history) or prev_plan
    )  # a history without plans (golden, API replays): the pipeline's recovered one
    carried = carried if carried is not None else (prev.perimeter.filters if prev is not None else None)
    if carried is not None or history:
        carried = _with_history_filters(
            carried, history
        )  # «ordénalos»: the entities of the last turns are all «previous»
    if prev is not None and not prev_groups:
        req = request_for(prev) if prev.intent in DATA_INTENTS else None
        prev_groups = tuple(req.group_by) if req is not None and req.group_by else ()
    unsupported = P.unsupported_filters(plan, question, carried, data, prev_groups)
    if plan.follow_up_of == "exclusión de clientes":  # the engine listed the perimeter's other clients itself (convops)
        unsupported = [f for f in unsupported if not str(f).startswith("Master Client Level 1 Name")]
    if plan.follow_up_of == "exclusión de valores":  # the other values of the ranked dimension, listed by the engine itself
        unsupported = []
    out = [f"el perímetro incluye {f}, que no sale de la pregunta ni de la conversación previa" for f in unsupported]
    if not P.mm_context(question, carried):
        clusters = P._labels(data, "Cluster")
        for k, v in plan.perimeter.filters.items():
            if C_dim(k) == "MM-Cluster" and all(P.fold(x) in clusters for x in P._vals(v)):
                out.append(
                    f"«{', '.join(P._vals(v))}» es un Cluster y la pregunta no dice Mid Market: el plan usa MM-Cluster (K-059)"
                )
    in_mm = any(
        C_dim(k) == "Segment" and P.fold(P.MM_SEGMENT) in {P.fold(x) for x in P._vals(v)}
        for k, v in plan.perimeter.filters.items()
    )
    if in_mm and "Cluster" in (plan.group_by or []):
        out.append(
            "en un perímetro Mid Market «por cluster» es MM-Cluster, no Cluster (K-059): las cifras difieren"
        )
    if "MM-Cluster" in (plan.group_by or []) and not (in_mm or P.mm_context(question, carried)):
        out.append("MM-Cluster sin Mid Market en la pregunta ni en la conversación: la palabra es un Cluster")
    countries = FU.countries_in(question)
    if len(countries) >= 2:
        dims = {C_dim(k) for k in plan.perimeter.filters} | set(plan.group_by or [])
        dims |= {C_dim(k) for side in plan.versus or [] for k in side.filters}  # a pair: one country per side
        if FU.COUNTRY_DIM not in dims:
            out.append(
                f"la pregunta compara dos países ({', '.join(countries)}) y el plan no usa Country/ Location: "
                f"{', '.join(sorted(d for d in dims if d)) or 'sin dimensión'}"
            )
    out += entity_reasons(question, plan, carried, data, answer_md, components)
    return out


def _filter_values(plan: Plan, carried: dict[str, Any] | None) -> set[str]:
    """Every value (folded) the plan filters on, in its perimeter, its sides and the conversation's perimeter."""
    from app.agents.consulta.v2 import perimeter as P

    sources = [plan.perimeter.filters, carried or {}]
    sources += [s.filters for s in plan.versus or []]
    return {fold(str(x)) for f in sources for v in f.values() for x in P._vals(v)}


_COUNTRY_FORMS = {"Spain": ("spain", "espana"), "Portugal": ("portugal",)}


def entity_reasons(
    question: str,
    plan: Plan,
    carried: dict[str, Any] | None,
    data: Any,
    answer_md: str | None = None,
    components: Sequence[dict[str, Any]] | None = None,
) -> list[str]:
    """(i, reverse) ISSUE-035: what the question NAMES must reach the plan, as `unsupported_filters` proves the
    forward direction. (a) a client or country the question asks for that is in neither the plan's perimeter (or
    sides), nor the conversation's, nor — for a ranking question, where a named client may be a row — the rows the
    answer lists; (b) a country or client the question removes («sin Portugal», «excepto Airbus») that the plan does
    not leave out: the engine has no negative filter, so the plan needs a filter on that dimension without the value.
    The recognisers are the engine's own (`v2.entities`): a phrase that resolves to no client is no entity."""
    from app.agents.consulta.v2 import entities as E

    if plan.intent not in DATA_INTENTS or data is None:
        return []
    out: list[str] = []
    held = _filter_values(plan, carried)
    group_dims = {C_dim(g) for g in (plan.group_by or [])}
    ex_countries, ex_clients = E.excluded(question, data)
    countries, clients = E.named_positive(question, data)
    shown = fold((answer_md or "") + " " + _component_text(components))
    for client in clients:
        if fold(client) in held or client in ex_clients:
            continue
        if E.asks_ranking(question) and (answer_md is None or fold(client) in shown):
            continue  # a named client may be a row of the ranking it asks about
        out.append(
            f"la pregunta nombra al cliente {client} y el plan no lo filtra ni lo lista: la respuesta no es la que se pide"
        )
    for country in countries:
        forms = _COUNTRY_FORMS.get(country, (fold(country),))
        if any(f in v for v in held for f in forms) or E.COUNTRY_DIM in group_dims:
            continue
        if any(f in fold(c) for c in clients for f in forms):
            continue  # «Iberdrola España»: the word belongs to the client
        out.append(f"la pregunta nombra {country} y el plan no filtra ni agrupa por país")
    for country in ex_countries:
        if not _leaves_out(plan, E.COUNTRY_DIM, country):
            out.append(f"la pregunta excluye {country} y el plan no lo deja fuera (el perímetro lo incluye)")
    for client in ex_clients:
        if not _leaves_out(plan, E.CLIENT_DIM, client):
            out.append(
                f"la pregunta excluye al cliente {client} y el plan no lo deja fuera (el perímetro lo incluye)"
            )
    return out


def _leaves_out(plan: Plan, dim: str, value: str) -> bool:
    """A filter on `dim` exists and does not hold `value` (the engine's way to exclude it)."""
    from app.agents.consulta.v2 import perimeter as P

    for k, v in plan.perimeter.filters.items():
        if C_dim(k) == dim:
            return all(fold(x) != fold(value) for x in P._vals(v))
    return False


def C_dim(key: str) -> str | None:  # noqa: N802
    from app.agents.consulta import catalog as C

    try:
        return C.resolve_dimension(key)
    except C.ToolError:
        return None


# ---------------------------------------------------------------- entry point
def check(
    question: str,
    plan: Plan,
    answer_md: str,
    data: DataAccess | None,
    history: Sequence[Any] | None = None,
    components: Sequence[dict[str, Any]] | None = None,
    findings: Sequence[Any] | None = None,
    evidence: Any | None = None,
    prev_plan: Plan | None = None,
) -> list[str]:
    """Every semantic reason to reject this answer (empty = passes)."""
    reasons = plan_reasons(question, plan, bool(history))
    if plan.intent in ("sin_fuente", "fuera_de_alcance"):
        return reasons
    bounds = perimeter_bounds(plan, data)
    own = engine_values(plan, data)
    reasons += magnitude_reasons(answer_md, bounds, own)
    reasons += component_magnitude_reasons(components, bounds, own)
    reasons += requested_metric_reasons(question, plan, answer_md, components)
    reasons += asked_figure_reasons(question, plan, answer_md, components)
    reasons += truncation_reasons(plan, components, answer_md)
    reasons += denial_reasons(question, plan, answer_md)
    reasons += derive_reasons(question, plan, answer_md, history)
    reasons += severity_reasons(question, plan, answer_md)
    reasons += identity_reasons(question, plan, answer_md)
    reasons += reconciliation_reasons(plan, answer_md, findings, evidence)
    reasons += coverage_reasons(plan, answer_md, components, findings)
    reasons += followup_reasons(question, plan, history)
    reasons += perimeter_reasons(
        question, plan, history, data, prev_plan=prev_plan, answer_md=answer_md, components=components
    )
    reasons += CO.inverted_exclusion_reasons(question, plan)
    reasons += CO.alerts_asked_reasons(question, plan)
    reasons += CO.degenerate_listing_reasons(question, plan)
    reasons += small_perimeter_reasons(question, plan, answer_md)
    reasons += zero_ranking_reasons(plan, data)
    reasons += conclusion_reasons(question, plan, answer_md, findings)
    if data is not None:
        reasons += completeness_reasons(question, plan, answer_md, data)
        reasons += claim_reasons(question, plan, answer_md, data)
        reasons += existence_denial_reasons(plan, answer_md, data)
    return reasons
