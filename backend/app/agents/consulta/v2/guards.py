"""Deterministic guards of the planner: the cases where a Haiku plan is unstable are decided by code, not by luck.

- «año pasado / año anterior / LFY / PY / vs PY» after a comparison word is the vs-LFY comparison of the LOADED
  close (Prior Year columns: GILC, CCI% B/(W) LFY), never another period. Without a comparison word it still is
  another period (sin_fuente).
- metric expansion: «CCI% vs plan y vs año pasado» -> CCI%, CCI% Plan, CCI% B/(W) Plan, CCI% LFY, CCI% B/(W) LFY;
  a deviation metric always comes with its real and plan columns.
- «en qué / por <dimensión>» on a plain value question -> composición (additive) / comparación (ratio) / detalle.
- «¿Cómo va X?» without a metric -> the overview metrics (Revenue, vs plan, Sales, CCI%).
- vague requests («Dame los datos») -> a clarification with example questions (no LLM, no figures).

TRACE: REQ FR-11 (TDS §7); ADR-0025; battery 2026-10-27 (g16) cases 1, 5, 6, 7
"""

from __future__ import annotations

import re

from app.agents.consulta import catalog as C
from app.agents.consulta.semantic import fold, load_semantic_layer
from app.agents.consulta.v2 import rules as R

# ---------------------------------------------------------------- vs last fiscal year
_LFY_WORD = r"(?:a[ñn]o\s+(?:pasado|anterior)|lfy|\bpy\b|prior\s+year|last\s+(?:fiscal\s+)?year|mismo\s+(?:mes|periodo)\s+del\s+a[ñn]o\s+(?:pasado|anterior))"
_LFY_ANY = re.compile(_LFY_WORD, re.I)
_PERIOD_IS_LFY = re.compile(rf"^\W*(?:{_LFY_WORD}|interanual|yoy|vs\s+(?:lfy|py))\W*$", re.I)


def is_lfy_comparison(question: str) -> bool:
    """True when the question compares with last year («frente al año pasado», «vs LFY», «interanual»)."""
    q = question or ""
    m = re.search(
        r"(?:frente\s+al?|vs\.?|versus|respecto\s+(?:a|al)|comparad\w+\s+con|contra|con\s+respecto\s+al|en\s+comparaci[oó]n\s+con)\s+(?:el\s+|al\s+|del\s+)?"
        + _LFY_WORD,
        q,
        re.I,
    )
    if m:
        return True
    if re.search(r"interanual|\byoy\b|\blfy\b|\bvs\.?\s*py\b", q, re.I):
        return True
    # «frente al plan y al año pasado»: a comparison word earlier in the sentence + «y/e (al/el) año pasado»
    return bool(
        re.search(
            r"(?:frente|vs\.?|versus|respecto|comparad\w+|contra)\b.{0,60}?\b(?:y|e|o)\s+(?:frente\s+)?(?:al?\s+|el\s+|del\s+)?"
            + _LFY_WORD,
            q,
            re.I,
        )
    )


def strip_lfy(question: str) -> str:
    """The question without its vs-LFY phrase, for the other-period / no-source guards."""
    q = _LFY_ANY.sub(" ", question or "")
    return re.sub(r"\b(?:lfy|py)\b", " ", q, flags=re.I)


def period_is_lfy(period: str | None) -> bool:
    return bool(period and _PERIOD_IS_LFY.match(fold(period)))


# ---------------------------------------------------------------- metric expansion
_CCI_FAMILY = {"CCI%", "CCI% Plan", "CCI% B/(W) Plan", "CCI% LFY", "CCI% B/(W) LFY"}
_BASES = ("Revenue", "Sales", "Contract CI")
_GILC = {"Revenue": "Rev GILC%", "Sales": "Sales GILC%"}
_VS_PLAN = re.compile(
    r"(?:frente\s+al?|vs\.?|versus|contra|respecto\s+(?:a|al)|comparad\w+\s+con|sobre)\s+(?:el\s+|al\s+|del\s+)?(?:plan|presupuesto|budget)|desviaci[oó]n|b/\(w\)",
    re.I,
)


def _base_of(metric: str) -> str | None:
    for suf in (" B/(W) Plan Operations", " B/(W) Plan", " Plan"):
        if metric.endswith(suf) and metric.removesuffix(suf) in _BASES:
            return metric.removesuffix(suf)
    return metric if metric in _BASES else None


def expand_metrics(metrics: list[str], question: str) -> list[str]:
    """Metrics the question implies (see module docstring); order: real, plan, vs plan, LFY, vs LFY, growth."""
    lfy, vs_plan = is_lfy_comparison(question), bool(_VS_PLAN.search(question or ""))
    out: list[str] = []

    def add(*ms: str) -> None:
        for m in ms:
            if m not in out:
                out.append(m)

    for m in metrics:
        base = _base_of(m)
        if m in _CCI_FAMILY:
            add("CCI%")
            if vs_plan or "Plan" in m:
                add("CCI% Plan", "CCI% B/(W) Plan")
            if lfy or "LFY" in m:
                add("CCI% LFY", "CCI% B/(W) LFY")
        elif base and (m.endswith("B/(W) Plan") or m.endswith(" Plan")):
            add(base, f"{base} Plan", f"{base} B/(W) Plan")
            if lfy and base in _GILC:
                add(_GILC[base])
        elif base:
            add(m)
            if vs_plan and base != "Contract CI" and m == base:
                add(f"{base} Plan", f"{base} B/(W) Plan")
            if lfy and base in _GILC:
                add(_GILC[base])
        else:
            add(m)
    return out


# ---------------------------------------------------------------- «en qué / por <dimensión>»
_BY = r"(?:en\s+qu[eé]s?|en\s+cu[aá]les?|por|seg[uú]n|entre|para\s+cada|por\s+cada|de\s+cada)\s+(?:los\s+|las\s+|el\s+|la\s+)?"


def infer_group_by(question: str) -> str | None:
    """The groupable dimension the question distributes by («en qué Service Groups», «por país»), else None."""
    layer = load_semantic_layer()
    q = fold(question)
    best: tuple[int, str] | None = None
    for syn, col in layer.dimension_synonyms().items():
        d = layer.dimension(col)
        if d is None or not d.groupable or d.kind == "id" or len(syn) < 2:
            continue
        if re.search(rf"{_BY}{re.escape(syn)}(?:s|es)?\b", q) and (best is None or len(syn) > best[0]):
            best = (len(syn), col)
    return best[1] if best else None


def group_intent(metrics: list[str]) -> str:
    """composicion (single additive k$/k€ metric) | comparacion (single ratio/pp) | detalle (several)."""
    if len(metrics) != 1:
        return "detalle"
    return "composicion" if C.resolve_metric(metrics[0]).unit in ("k$", "k€") else "comparacion"


# ---------------------------------------------------------------- overview / vague
OVERVIEW_METRICS = ["Revenue", "Revenue B/(W) Plan", "Sales", "CCI%"]
_OVERVIEW = re.compile(
    r"^\s*¿?\s*(?:y\s+)?(?:c[oó]mo\s+(?:va|van|est[aá]n?|vamos|queda|ha\s+ido|fue)|qu[eé]\s+tal|dame\s+(?:el\s+)?(?:resumen|estado|situaci[oó]n))\b",
    re.I,
)
_METRIC_WORDS = re.compile(
    r"revenue|sales|ventas|ingresos|cci|margen|backlog|b2b|\bbd\b|missing|gilc|plan|desviaci|b/\(w\)|alert|calidad",
    re.I,
)


def is_overview(question: str) -> bool:
    """«¿Cómo va el bloque NS?»: a status question with no metric named."""
    return bool(_OVERVIEW.search(question or "")) and not _METRIC_WORDS.search(question or "")


_VAGUE = re.compile(
    r"^\s*¿?\s*(?:dame|dime|mu[eé]strame|ens[eé][ñn]ame|quiero|necesito|pasa(?:me)?|sac(?:a|ame))\s+(?:los\s+|todos\s+los\s+|tus\s+|las\s+|todas\s+las\s+|todo\s+)?(?:datos|cifras|n[uú]meros|informaci[oó]n|todo|resultados)\s*[.?!]*\s*$",
    re.I,
)
CLARIFY = (
    "¿Qué datos necesitas? Puedo responder sobre las cifras del cierre PRD de Sep FY27 (Book1): Sales, Revenue, "
    "CCI%, backlog, Missing Revenues, desviaciones vs plan y alertas. Por ejemplo:\n"
    "- ¿Cómo va el Revenue total de SPP frente al plan?\n"
    "- ¿Qué Sub-CG tiene peor Revenue frente al plan?\n"
    "- ¿Qué explica la desviación de Sales vs plan? Separa las pequeñas cuentas."
)


def is_vague_request(question: str) -> bool:
    return bool(_VAGUE.match(question or ""))


_BARE_RANKING = re.compile(
    r"^\s*¿?\s*(?:(?:cu[aá]l|qui[eé]n)\s+(?:es|son)\s+|dime\s+|dame\s+|mu[eé]strame\s+|ens[eé][ñn]ame\s+)?(?:el|la|los|las)\s+"
    r"(?:top(?:\s+\d+)?|(?:mejor|peor)(?:es)?(?:\s+\d+)?(?:\s+(?:cliente|cuenta)s?)?|(?:\d+\s+)?(?:mejor|peor)(?:es)?\s+(?:cliente|cuenta)s?)\s*[?.!]*\s*$",
    re.I,
)
RANKING_CLARIFY = (
    "¿El mejor (o el peor) según qué métrica? Dime una y el perímetro y te lo saco, por ejemplo: Revenue, Revenue frente al plan "
    "(B/(W) Plan), Sales, CCI% o backlog; y si es por cliente, por Sub-CG o por cluster."
)


def is_bare_ranking(question: str, has_history: bool = False) -> bool:
    """«el mejor cliente», «dime el top»: a ranking with neither a metric nor a dimension that has a default. There is no
    canonical «mejor cliente» (largest? most profitable? best against plan?), so it is asked, never guessed (qset S260, S271).
    «el peor Sub-CG» is different: a deviation ranking of the portfolio vs plan is the controller's reading, answered with the
    assumption stated (`R.assumed_ranking_metric`). With a conversation the words refer to it («¿y el mejor?»)."""
    return not has_history and bool(_BARE_RANKING.match(question or ""))


_POSITIVE = re.compile(
    r"mejor|a\s+favor|positiv|por\s+encima|encima\s+del\s+plan|sobrecumpl|supera|best|crecen|crece|ganan",
    re.I,
)


def wants_worst_first(question: str, metrics: list[str]) -> bool:
    """A deviation ranking says nothing about the sign unless the question does («más desviación», «mayor
    desviación»): worst first, the controller's reading. The planner flipped it to desc in 1 of 3 runs (golden Q19)."""
    return bool(metrics) and "B/(W)" in metrics[0] and not _POSITIVE.search(question or "")


_CHART = re.compile(
    r"\bgr[aá]fic[oa]s?\b|\bgrafica(?:r|me|s)?\b|\bchart\b|\bplot\b|\bdibuja\w*|\bbarras\b|\bhistograma\b",
    re.I,
)


def asks_for_chart(question: str) -> bool:
    """«grafica el revenue … por cliente», «gráfico de barras»: a chart was asked for in words, so it is drawn even where the
    policy would give a table (more than 12 groups, qset S314)."""
    return bool(_CHART.search(question or ""))


def asks_for_table(question: str) -> bool:
    return bool(re.search(r"\btabla\b", question or "", re.I))


# «B2B total de SPP (Sales entre Revenue)»: the parenthesis / phrase DEFINES the ratio, it does not ask for two more
# metrics (bank baseline CT-02: check (f) counted Sales and Revenue as extra requested metrics and rejected the answer)
_DEFINITION = re.compile(
    r"\([^)]*\b(?:entre|sobre|dividid\w*|/|÷|seg[uú]n|=)[^)]*\)"
    r"|\b(?:sales|ventas)\s+(?:entre|sobre|dividid\w*\s+(?:entre|por)|/)\s+(?:el\s+)?(?:revenue|ingresos)\b",
    re.I,
)


def _metric_hits(question: str) -> list[tuple[int, int, str]]:
    q = fold(_DEFINITION.sub(" ", question or ""))
    names = {fold(k.key): k.key for k in load_semantic_layer().kpis}
    names.update(load_semantic_layer().metric_synonyms())
    return sorted(
        (m.start(), m.end(), key)
        for name, key in names.items()
        if len(name) >= 3 and (m := re.search(rf"(?<![\w/]){re.escape(name)}(?![\w/(%])", q))
    )


def metrics_in_question(question: str) -> list[str]:
    """Metric keys / synonyms named in the question, in order of appearance (only used for «tabla de X y Y por Z»)."""
    return list(dict.fromkeys(key for _, _, key in _metric_hits(question)))


def requested_metrics(question: str) -> list[str]:
    """The metrics the question names, ONE per family (revenue, sales, margin, b2b, backlog, missing), in order of
    appearance: «Revenue y CCI% por cluster» -> [Revenue, CCI%]. A plan that drops one is incomplete (fit audit #5)."""
    hits = _metric_hits(question)
    out: dict[str, str] = {}
    for a, b, key in hits:
        if any(c <= a and b <= d and (c, d) != (a, b) for c, d, _ in hits):
            continue  # «Revenue» inside «Missing Revenue» is not a second metric
        fam = R.metric_family(key) or key
        out.setdefault(fam, key)
    return list(out.values())


def merge_metrics(a: list[str], b: list[str]) -> list[str]:
    return list(dict.fromkeys([*a, *b]))


SMALL_CLIENTS_CLARIFY = (
    "«Clientes pequeños» puede ser tres cosas distintas, y las cifras cambian: (1) las pequeñas cuentas del cierre (Sub-CG 0, el plan "
    "sin cliente asignado), (2) la cola larga de clientes con poco Revenue (¿por debajo de qué importe?) o (3) los clientes de menor "
    "Revenue de un perímetro concreto. ¿Cuál quieres, y de qué métrica (Revenue, Sales, plan)?"
)


def is_ambiguous_small_clients(question: str) -> bool:
    """«los clientes pequeños, ¿cuánto suman?»: not the product term «pequeñas cuentas» (Sub-CG 0): asked, never guessed (qset S347)."""
    q = question or ""
    return bool(
        re.search(r"\bclientes?\s+peque[ñn][oa]s?\b|\bcuentas?\s+peque[ñn][oa]s?\b", q, re.I)
    ) and not re.search(r"peque[ñn]as?\s+cuentas|sub-?cg\s*0|sin\s+cliente", q, re.I)
