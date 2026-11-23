"""Deterministic reading rules of Consulta v2 (independent evaluation 2026-10-28, g18): what a question MEANS is
decided by code, not by the luck of a Haiku plan.

- vs LFY on Revenue / Sales / clients = Restated - Prior Year in k€ (+ GILC %), never CCI% pp unless the question
  names the margin (`fix_lfy`, `names_margin`);
- action questions («¿qué debería hacer esta semana…?») -> intent `acciones` (`is_action_question`);
- thresholds and counts («B2B por debajo de 0,5», «cuántos clientes por debajo del plan de Sales») -> a `Condition`
  the engine evaluates over every group (`parse_condition`);
- «meses de backlog» -> the derived figure Current FY Backlog / Revenue (`wants_backlog_months`);
- the metric FAMILY a question names (`question_families`) vs the one a plan carries (`plan_families`): the
  verifier uses both to reject a plan that answers another metric.

TRACE: REQ FR-11 (TDS §7); ADR-0025; independent evaluation g18 (Q03, C1.2, Q07, C4.3, Q11, Q19, Q23)
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.agents.consulta.semantic import fold
from app.analysis.contracts import Condition

CLIENT_DIM = "Master Client Level 1 Name"
LFY_PLAN_METRICS = ("Revenue B/(W) LFY", "Rev GILC%")
LFY_SALES_METRICS = ("Sales B/(W) LFY", "Sales GILC%")

# ---------------------------------------------------------------- typos
_TYPO_TARGETS = ("revenue", "clientes", "cliente", "cuentas", "cluster", "backlog", "margen", "desviacion",
                 "cuenta", "plan", "sales", "ventas", "ingresos")  # fmt: skip
_WORD = re.compile(r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñ]{4,}")
_ENGLISH_WORDS = frozenset(
    {"clients", "client", "accounts", "account", "sales", "plans"}
)  # product words, not typos


def _is_adjacent_swap(a: str, b: str) -> bool:
    return (
        len(a) == len(b)
        and sum(x != y for x, y in zip(a, b, strict=True)) == 2
        and any(a[i] == b[i + 1] and a[i + 1] == b[i] for i in range(len(a) - 1))
    )


def _one_edit(a: str, b: str) -> bool:
    """One inserted / deleted letter (never a substitution: «cuantas» is not a typo of «cuentas»)."""
    if abs(len(a) - len(b)) != 1:
        return False
    a, b = (a, b) if len(a) < len(b) else (b, a)
    return any(b[:i] + b[i + 1 :] == a for i in range(len(b)))


def fold_typos(question: str) -> str:
    """«top 3 cleintes por reveneu vs plna» -> «top 3 clientes por revenue vs plan» before anything reads it: a word
    one adjacent swap away from a metric / entity word of the product (any length >= 4) or one letter missing /
    extra in a word of >= 7 letters is that word. Short words never change by a single edit («plana» stays)."""
    from app.agents.consulta.semantic import fold as _fold

    def fix(m: re.Match[str]) -> str:
        w = m.group(0)
        f = _strip_acc(_fold(w))
        if f in _TYPO_TARGETS or f in _ENGLISH_WORDS:
            return w
        for t in _TYPO_TARGETS:
            if f + "s" == t or t + "s" == f:  # singular / plural is not a typo
                return w
            if _is_adjacent_swap(f, t) or (
                len(t) >= 6 and _one_edit(f, t) and f[0] == t[0] and not (t.startswith(f) or f.startswith(t))
            ):  # «client» (English) is a prefix of «cliente»: not a typo
                return t if w.islower() else t.capitalize()
        return w

    return _WORD.sub(fix, question or "")


def _strip_acc(s: str) -> str:
    import unicodedata

    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


# ---------------------------------------------------------------- metric families
_MARGIN = re.compile(r"\bcci\b|cci\s*%|\bmargen\b|\bmargin\b|contract ci|\bcoci\b", re.I)
_B2B = re.compile(r"\bb2b\b|book[- ]to[- ]bill|sales\s+entre\s+revenue", re.I)
_BACKLOG = re.compile(r"backlog", re.I)
_MISSING = re.compile(r"missing", re.I)
_SALES = re.compile(r"\bsales\b|\bventas\b|contrataci[oó]n", re.I)
_REVENUE = re.compile(r"\brevenue\b|\bingresos\b|facturaci[oó]n|\brev\b", re.I)


def question_families(question: str) -> set[str]:
    """Metric families the question NAMES (margin, b2b, backlog, missing, sales, revenue); empty = none named."""
    q = question or ""
    out = {
        fam
        for fam, rx in (
            ("margin", _MARGIN),
            ("b2b", _B2B),
            ("backlog", _BACKLOG),
            ("missing", _MISSING),
            ("sales", _SALES),
            ("revenue", _REVENUE),
        )  # fmt: skip
        if rx.search(q)
    }
    return out


# alert rules by metric family (config/alerts.yaml rule names): the catalog's own naming
ALERT_RULE_RX = {
    "missing": re.compile(r"missing\s*rev", re.I),
    "revenue": re.compile(r"^revenue\b", re.I),
    "sales": re.compile(r"^sales\b", re.I),
    "margin": re.compile(r"^cci", re.I),
}


def alert_family_in(question: str) -> str | None:
    """The one metric family an alert question names («alertas de missing rev»); None when none or several."""
    fams = question_families(question) & set(ALERT_RULE_RX)
    if "missing" in fams:
        fams.discard("revenue")  # «missing rev» also matches the «rev» abbreviation of Revenue
    return next(iter(fams)) if len(fams) == 1 else None


def metric_families(metric: str) -> set[str]:
    """Every family a metric belongs to: a composite such as «Rev Total (Incl. Missing Rev)» is Revenue AND Missing Rev
    (it used to be «missing» only, so «Revenue incluyendo Missing Rev» was rejected as a missing metric, CT-09/10)."""
    m = metric.casefold()
    fams: set[str] = set()
    if "backlog" in m:
        fams.add("backlog")
    if "missing" in m:
        fams.add("missing")
    if "b2b" in m:
        fams.add("b2b")
    if m.startswith(("cci", "contract ci")):
        fams.add("margin")
    elif m.startswith("sales"):
        fams.add("sales")
    elif m.startswith(("revenue", "rev ", "rev total")):
        fams.add("revenue")
    return fams


_FAMILY_ORDER = (
    "backlog",
    "b2b",
    "margin",
    "sales",
    "revenue",
    "missing",
)  # the PRIMARY family of a composite


def metric_family(metric: str) -> str | None:
    """The primary family of a metric (composites: the base measure wins over the Missing Rev add-on)."""
    fams = metric_families(metric)
    return next((f for f in _FAMILY_ORDER if f in fams), None)


def plan_families(metrics: list[str]) -> set[str]:
    return {f for m in metrics for f in metric_families(m)}


def names_margin(question: str) -> bool:
    return bool(_MARGIN.search(question or ""))


# ---------------------------------------------------------------- vs LFY
_NUM_WORDS = {"un": 1, "una": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7,
              "ocho": 8, "nueve": 9, "diez": 10}  # fmt: skip
_RANK_CUE = re.compile(
    r"\b(?:los|las)\s+(?:\d+|un|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez)\s+\w+"
    r"|\btop\s*\d+|\bqu[eé]\s+(?:cliente|cuenta|industria|cluster|sub-?cg|sector|servicio|bloque|segmento)s?\b"
    r"|\bcu[aá]l(?:es)?\s+(?:son\s+)?(?:los\s+|las\s+)?(?:\w+\s+)?(?:clientes?|cuentas?)\b",
    re.I,
)
_DOWN = re.compile(
    r"\bca[ií]d\w*|\bcae[n]?\b|\bbaj\w+|decrec\w*|pierd\w*|menos\b|\bpeor(?:es)?\b|retroced\w*", re.I
)
_UP = re.compile(r"\bcrec\w*|\bsub\w+|\bgan\w+|\bmejor(?:es)?\b|aument\w*|\bmás\s+crecimiento", re.I)


def lfy_order(question: str) -> str:
    """Direction of a vs-LFY ranking: asc (the biggest drops), desc (the biggest rises) or abs (the biggest moves in
    either direction: the meeting's «más desviación»)."""
    q = question or ""
    if _DOWN.search(q) and not _UP.search(q):
        return "asc"
    if _UP.search(q) and not _DOWN.search(q):
        return "desc"
    return "abs"


_ABS_WORDS = re.compile(
    r"valor\s+absoluto|en\s+ambos\s+sentidos|suben?\s+y\s+bajan?|m[aá]s\s+(?:cambio|movimiento|variaci[oó]n)",
    re.I,
)


def wants_abs(question: str) -> bool:
    """Only an explicit wording asks for the biggest moves in either direction on a plan ranking; the default of a
    deviation ranking is worst first."""
    return bool(_ABS_WORDS.search(question or ""))


def count_in(question: str) -> int | None:
    q = fold(question)
    m = re.search(
        r"\b(?:los|las|top)\s*(\d+)\b|\b(?:los|las)\s+(un|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez)\b",
        q,
    )
    if not m:
        return None
    return int(m.group(1)) if m.group(1) else _NUM_WORDS[m.group(2)]


_DIM_NOUNS = (
    (re.compile(r"\bclientes?\b|\bcuentas?\b"), CLIENT_DIM),
    (re.compile(r"\bindustrias?\b|\bsub-?cg\b|\bsectores?\b"), "Sub-CG"),
    (re.compile(r"\bclusters?\b"), "Cluster"),
    (re.compile(r"\bservice\s+groups?\b|\bservicios?\b"), "Service Group"),
)


def rank_dimension(question: str) -> str | None:
    q = fold(question)
    for rx, dim in _DIM_NOUNS:
        if rx.search(q):
            return dim
    return None


@dataclass(frozen=True)
class LfyFix:
    intent: str
    metrics: list[str]
    group_by: list[str] | None
    order: str | None
    n: int | None


def lfy_metrics(question: str, prev_metrics: list[str] | None = None) -> tuple[str, str]:
    """(base, GILC key): Sales when the question (or the plan it follows) speaks of Sales, otherwise Revenue."""
    q = question or ""
    if _SALES.search(q) and not _REVENUE.search(q):
        return "Sales", "Sales GILC%"
    if not q.strip() and prev_metrics and plan_families(prev_metrics) == {"sales"}:
        return "Sales", "Sales GILC%"
    return "Revenue", "Rev GILC%"


def fix_lfy(
    question: str,
    intent: str,
    metrics: list[str],
    group_by: list[str] | None,
    order: str | None,
    n: int | None,
) -> LfyFix | None:
    """«respecto / frente / vs el año pasado / LFY» on Revenue, Sales or clients = the vs-LFY comparison of the loaded
    close: Restated - Prior Year in k€ + GILC %. Applies unless the question names the margin (then CCI% pp is
    right) or another metric (B2B, backlog, Missing Rev). Returns None when nothing changes."""
    fam = question_families(question)
    if "margin" in fam or fam & {"b2b", "backlog", "missing"}:
        return None
    base, gilc = lfy_metrics(question, metrics)
    delta = f"{base} B/(W) LFY"
    cue = bool(_RANK_CUE.search(question or ""))
    if intent == "ranking_desviacion" or (cue and intent in ("valor", "ranking_desviacion", "comparacion")):
        dim = (group_by or [None])[0] or rank_dimension(question) or CLIENT_DIM
        return LfyFix(
            "ranking_desviacion", [delta, gilc], [dim], lfy_order(question), n or count_in(question)
        )
    if intent == "comparacion" and group_by:
        return LfyFix("comparacion", [delta, gilc], group_by, lfy_order(question), n)
    if intent == "valor":
        return LfyFix("valor", [f"{base} Restated", f"{base} Prior Year", delta, gilc], group_by, order, n)
    return None


def is_lfy_metric(metric: str) -> bool:
    return "LFY" in metric or "GILC" in metric or metric.endswith(("Restated", "Prior Year"))


# ---------------------------------------------------------------- action questions
_ACTION = re.compile(
    r"qu[eé]\s+(?:deber[ií]a|debo|tengo\s+que|hay\s+que|puedo)\s+(?:hacer|priorizar|perseguir|revisar|mirar|atacar)"
    r"|qu[eé]\s+(?:hago|priorizo|persigo|reviso|miro|ataco|atiendo|gestiono|resuelvo|trabajo|toco|cierro)\b"
    r"|qu[eé]\s+(?:es|hay)\s+(?:lo\s+m[aá]s\s+)?(?:urgente|prioritario)|qu[eé]\s+(?:debo|tengo\s+que|hay\s+que)\s+atender"
    r"|qu[eé]\s+(?:tengo|me\s+queda|hay)\s+pendiente"
    r"|qu[eé]\s+(?:acciones|tareas)\b|\b(?:mis|las)\s+(?:acciones|tareas)\b|tareas\s+pendientes|pendientes?\s+(?:esta|de\s+esta)\s+semana"
    r"|por\s+d[oó]nde\s+(?:empiezo|empezar)|en\s+qu[eé]\s+(?:me\s+centro|me\s+enfoco|me\s+fijo|centrarme|enfocarme|fijarme|centrar(?:nos)?)|a\s+qu[eé]\s+dedico"
    r"|pr[oó]ximos\s+pasos|qu[eé]\s+prioridades|qu[eé]\s+(?:necesita|requiere)\s+(?:mi\s+)?atenci[oó]n",
    re.I,
)


def is_action_question(question: str) -> bool:
    return bool(_ACTION.search(question or "")) or is_committee_agenda(question)


_OWNER_Q = re.compile(
    r"\ba\s+qui[eé]n\s+(?:llamo|contacto|escribo|pregunto|pido|acudo|reclamo|me\s+dirijo|le\s+(?:pido|escribo))"
    r"|\bqui[eé]n\s+(?:es|son|ser[aá]|est[aá]\s+a\s+cargo|se\s+encarga|lleva|gestiona)\b[^?]{0,30}\b(?:responsable|due[ñn]o|gestor|manager|encargad[oa]|cuenta|cartera|bloque)"
    r"|\b(?:responsable|due[ñn]o|encargad[oa])\s+de\s+(?:la\s+cuenta|la\s+cartera|el\s+bloque|\w+)\b[^?]{0,20}\bc[oó]mo\s+se\s+llama"
    r"|\bc[oó]mo\s+se\s+llama\s+(?:el|la)\s+(?:responsable|due[ñn]o|gestor)",
    re.I,
)


def is_owner_question(question: str) -> bool:
    """«¿A quién llamo para recuperar el Missing Rev?», «¿Quién es el responsable de LS? ¿cómo se llama?»: the answer is
    the block code (and the manager if the users store has one), never an invented name (qset P14, D6)."""
    return bool(_OWNER_Q.search(question or ""))


_COMMITTEE = re.compile(
    r"\btemas?\s+(?:para|del|de|que\s+llevo\s+(?:a|al))\s+(?:el\s+|la\s+)?(?:comit[eé]|reuni[oó]n)"
    r"|(?:prep[aá]ra(?:me)?|dame|dime)\b.{0,30}\b(?:3|tres)\s+temas\b"
    r"|\bagenda\s+(?:del|de(?:l)?)\s+comit[eé]|\bqu[eé]\s+llevo\s+(?:al|a\s+la)\s+(?:comit[eé]|reuni[oó]n)"
    r"|\b(?:3|tres)\s+temas\s+(?:para|del)\s+(?:el\s+)?comit[eé]",
    re.I,
)


def is_committee_agenda(question: str) -> bool:
    """«Prepárame los 3 temas para el comité»: the CG Lead lens agenda («3 temas para el comité»), not «sin fuente»."""
    return bool(_COMMITTEE.search(question or ""))


# ---------------------------------------------------------------- definition vs value («Sales B/(W) Plan estándar de SPP»)
_ASKS_DEFINITION = re.compile(
    r"qu[eé]\s+(?:es|son|significa|significan|mide|miden|incluye|representa|quiere\s+decir|quieren\s+decir|entiendes?)|significad|defin[ei]|definici"
    r"|f[oó]rmula|c[oó]mo\s+(?:se\s+)?(?:calcula|define|obtiene|mide|lee)|a\s+qu[eé]\s+se\s+refiere|en\s+qu[eé]\s+consiste|expl[ií]c"
    r"|diferencia\s+(?:entre|de)|para\s+qu[eé]\s+sirve|cu[aá]l\s+es\s+la\s+(?:definici|f[oó]rmula)|\bsiglas\b|\bqu[eé]\s+quiere",
    re.I,
)


def asks_definition(question: str) -> bool:
    """A definition is asked in words («¿qué es…?», «cómo se calcula», «diferencia entre…»). «Sales B/(W) Plan estándar de
    SPP» names a metric and a perimeter: it asks for the VALUE, even when the planner said `definicion` (bank CG-31)."""
    return bool(_ASKS_DEFINITION.search(question or ""))


# ---------------------------------------------------------------- elliptical questions («¿cuánto tiene exactamente?»)
_REFERS = re.compile(
    r"\b(?:tiene|tienen|tuvo|exactamente|exacto|ese|esa|esos|esas|este|esta|su|sus|dicho|mismo)\b", re.I
)
_OWN_SCOPE = re.compile(
    r"\b(?:total|spp|todo|todos|todas|cierre|global|general|cartera|por\s+\w+|ranking|top|peor(?:es)?|mejor(?:es)?|cada|sub-?cg|cluster|segmento)\b",
    re.I,
)


def refers_to_previous(question: str) -> bool:
    """«¿cuánto Missing Rev tiene exactamente?» after «¿y Airbus?»: a short question with a third-person cue and no scope of
    its own is about the client the conversation was on (qset M40.T3: the planner dropped Airbus and answered the total)."""
    q = question or ""
    return len(q.split()) <= 9 and bool(_REFERS.search(q)) and not _OWN_SCOPE.search(q)


# ---------------------------------------------------------------- shares («mix», «reparto»; qset S092 S094)
_SHARES = re.compile(
    r"\bmix\b|\breparto\b|\bdistribuci[oó]n\b|\bcomposici[oó]n\b|\bcuotas?\b|\bpeso\s+(?:de|por|relativo)\b|\bporcentajes?\b"
    r"|\bqu[eé]\s+(?:%|porcentaje|parte)\b|\bcu[aá]nto\s+(?:pesa|pesan|supone|suponen|representa|representan)\b|\bse\s+reparte",
    re.I,
)


def asks_shares(question: str) -> bool:
    """«TOW mix: Consulting vs Managed Services», «reparto España vs Portugal en revenue»: the parts of an additive total with
    their share of it (a composition), not the value of each side."""
    return bool(_SHARES.search(question or ""))


# ---------------------------------------------------------------- CCI% of the backlog (qset S174)
_BACKLOG_MARGIN = re.compile(
    r"(?:cci\s*%?|\bmargen(?:es)?\b|\bmargin\b|contract\s+ci)\s+(?:(?:de|del|sobre|en)\s+(?:el\s+|los\s+)?)?backlog"
    r"|\bbacklog\s+(?:cci\s*%|margen|margin)",
    re.I,
)


def asks_backlog_margin(question: str) -> bool:
    """«CCI% del backlog de Pharma»: the backlog has no CCI% of its own (the «* CCI % Backlog» columns are per-row
    percentages that do not add up, K-056); the question is declined, never answered with the CCI% of the month."""
    return bool(_BACKLOG_MARGIN.search(question or ""))


# ---------------------------------------------------------------- backlog months
_BACKLOG_MONTHS = re.compile(
    r"meses\s+de\s+backlog|backlog\s+en\s+meses|months?\s+of\s+backlog|cobertura\s+(?:de\s+)?(?:backlog|en\s+meses)"
    r"|cu[aá]ntos\s+meses\b.{0,40}\bbacklog|backlog\b.{0,30}\bcu[aá]ntos\s+meses",
    re.I,
)


BACKLOG_QUARTERS = (
    "Current FYQ1 Backlog",
    "Current FYQ2 Backlog",
    "Current FYQ3 Backlog",
    "Current FYQ4 Backlog",
)
_BY_QUARTER = re.compile(
    r"\bpor\s+trimestres?\b|\btrimestral(?:es|mente)?\b|\bpor\s+q[1-4]?\b|\bpor\s+quarters?\b|\bcada\s+trimestre\b",
    re.I,
)


def wants_backlog_by_quarter(question: str) -> bool:
    """«gráfico de backlog por trimestre»: the four Current FYQn Backlog columns of the loaded close side by side (the
    `Quarter` column holds only the quarter of the close, so grouping by it gave «100 % en Q1», qset S311)."""
    q = question or ""
    return bool(_BACKLOG.search(q) and _BY_QUARTER.search(q)) and not wants_backlog_months(q)


def wants_backlog_months(question: str) -> bool:
    return bool(_BACKLOG_MONTHS.search(question or ""))


_MONTHS_FU = re.compile(
    r"^\s*¿?\s*(?:y\s+)?(?:(?:cu[aá]ntos?\s+)?meses(?:\s+de\s+(?:revenue|ingresos|facturaci[oó]n|cobertura))?(?:\s+(?:son|ser[ií]an|equivale\w*|supone\w*|representa\w*))?"
    r"|en\s+(?:cu[aá]ntos\s+)?meses|(?:ex)?pr[eé]sa\w*\s+en\s+meses|p[aá]sa\w*\s+a\s+meses)\s*[?.!]*\s*$",
    re.I,
)


def is_months_follow_up(question: str) -> bool:
    """«¿en meses?», «¿cuántos meses son?», «¿y cuántos meses de Revenue son?»: the months of the backlog just shown
    (the question never says «backlog»: the previous answer is the subject)."""
    return bool(_MONTHS_FU.match(question or ""))


# ---------------------------------------------------------------- metric identity inside a family (bank baseline P4)
_NEXT_FY = re.compile(
    r"pr[oó]ximo\s+a[ñn]o|a[ñn]o\s+que\s+viene|next\s+fy|ejercicio\s+siguiente|a[ñn]o\s+siguiente|\b(?:del|el)\s+siguiente\b",
    re.I,
)
_BACKLOG_PERIODS = re.compile(r"\bq[1-4]\b|trimestr|\bfyq|a[ñn]o|ejercicio|\bfy\b|actual|corriente", re.I)
_BACKLOG_TOTAL_WORD = re.compile(r"backlog\s+total|total\s+backlog|backlog\s+en\s+total", re.I)
_TOTAL_WORD = re.compile(r"\ben\s+total\b|\btotal\b", re.I)
_ATTAINMENT = re.compile(
    r"cumplimiento\s+(?:del\s+)?plan|grado\s+de\s+cumplimiento|attainment|(?:%|porcentaje)\s+(?:del|de)\s+plan|vs\.?\s+plan\s*%",
    re.I,
)
_BD_OVER_REV = re.compile(r"(?:sobre|entre|/|%\s+(?:de|del|s/))\s*(?:el\s+)?revenue|bd\s*%|% bd", re.I)
_AMOUNT_CUE = re.compile(r"contract\s+ci|\bcoci\b|k\$|importe", re.I)
_RATE_CUE = re.compile(r"cci\s*%|%|margen|margin|porcentaje", re.I)
_EUROS = re.compile(r"\ben\s+euros?\b|\ben\s+€|\bk€\b|\ben\s+eur\b", re.I)
_LOCAL_CCY_CUE = re.compile(r"restated|moneda\s+local|prior\s+year|lfy|a[ñn]o\s+(?:pasado|anterior)", re.I)


_BW_VARIANTS = re.compile(
    r"b/\(w\)[^?]{0,40}\b(?:operations|est[aá]ndar)\b|\b(?:operations|est[aá]ndar)\b[^?]{0,40}b/\(w\)"
    r"|difiere[^?]{0,20}b/\(w\)|b/\(w\)[^?]{0,40}\b(?:summary|hojas)\b",
    re.I,
)


def wants_bw_variants(question: str) -> bool:
    """«Diferencia entre B/(W) Plan y B/(W) Plan Operations», «¿por qué difiere el B/(W) entre Summary y el resto?»: both
    variants side by side (K-015), never «sin fuente» (qset S113, S232). A question about the ALERT is not this."""
    q = question or ""
    return bool(_BW_VARIANTS.search(q)) and not re.search(r"alert|coheren", q, re.I)


_EXCL_SMALL = re.compile(
    r"\b(?:sin(?:\s+contar)?|quitando|excluyendo|descontando|salvo|menos|aparte\s+de|sin\s+incluir)\s+(?:las?\s+|todas\s+las\s+)?"
    r"(?:peque[ñn]as?\s+cuentas?|small\s+accounts?|sub-?cg\s*(?:0|«0»)|cartera\s+sin\s+cliente)",
    re.I,
)
_SMALL_SHARE_OF_GAP = re.compile(
    r"cu[aá]nto\s+de\s+la\s+desviaci[oó]n\b.{0,60}\b(?:son|es|viene\s+de|vienen\s+de|se\s+debe\s+a|corresponde\s+a)\s+(?:las?\s+)?peque[ñn]as?\s+cuentas?"
    r"|qu[eé]\s+(?:parte|porcentaje|%)\s+de\s+la\s+desviaci[oó]n\b.{0,60}peque[ñn]as?\s+cuentas?",
    re.I,
)


def excludes_small_accounts(question: str) -> bool:
    """«Revenue total sin pequeñas cuentas», «% de cada Sub-CG … sin contar pequeñas cuentas»: the figure WITHOUT the
    small-accounts bucket (qset P10: S095 inverted it into Sub-Ind = 0)."""
    return bool(_EXCL_SMALL.search(question or ""))


def asks_small_share_of_gap(question: str) -> bool:
    """«¿Cuánto de la desviación de Revenue vs plan son pequeñas cuentas?»: the bridge (small accounts + performance)."""
    return bool(_SMALL_SHARE_OF_GAP.search(question or ""))


def is_attainment(question: str) -> bool:
    return bool(_ATTAINMENT.search(question or ""))


def wants_euros(question: str) -> bool:
    """«Dame el Revenue de SPP en euros»: a currency conversion nobody can do (k$ is the global currency, Restated is
    local-currency k€ of another basis, K-030); the answer says so and gives both figures, it never relabels one."""
    q = question or ""
    return bool(_EUROS.search(q)) and not _LOCAL_CCY_CUE.search(q)


def fix_metrics(question: str, metrics: list[str]) -> list[str]:
    """The metric a question NAMES in words the Haiku plan often gets wrong (all deterministic, no LLM):
    - «del año en curso» -> Current FY Backlog, «próximo año» -> Next FY Backlog (not Total Backlog: CL-17);
    - «Business Development sobre Revenue» -> BD% Rev (CT-17);
    - «cumplimiento del plan» -> Revenue vs Plan % + the deviation (MM-06: the plan had CCI% B/(W) Plan);
    - «margen» (a rate) -> CCI%, not the Contract CI amount (MT-23); a bare «cci» shows both (AD-20)."""
    q = question or ""
    out = list(metrics)
    fam = question_families(q)
    if "backlog" in fam and not wants_backlog_months(q):
        wants = [
            m
            for m, rx in (
                ("Total Backlog", _BACKLOG_TOTAL_WORD),
                ("Current FY Backlog", _CURRENT_FY),
                ("Next FY Backlog", _NEXT_FY),
            )
            if rx.search(q)
        ]
        if (
            not wants
            and not wants_backlog_months(q)
            and not _BACKLOG_PERIODS.search(q)
            and ("Current FY Backlog" in out or "Next FY Backlog" in out)
        ):
            out = [
                "Total Backlog" if m in ("Current FY Backlog", "Next FY Backlog") else m for m in out
            ]  # «backlog» alone = Total Backlog (S170)
        if (
            len(wants) >= 2
        ):  # «el del año en curso y el del siguiente», «backlog total y cuánto es del año en curso» (S165 S328 S341)
            kept = [m for m in out if m not in ("Total Backlog", "Current FY Backlog", "Next FY Backlog")]
            out = [*wants, *kept]
        else:
            want = (
                "Next FY Backlog"
                if _NEXT_FY.search(q)
                else "Current FY Backlog"
                if _CURRENT_FY.search(q)
                else None
            )
            if want:
                out = [
                    want if m in ("Total Backlog", "Current FY Backlog", "Next FY Backlog") else m
                    for m in out
                ]
                if want not in out:
                    out.append(want)
    if {"Business Development", "Revenue"} <= set(out) and _BD_OVER_REV.search(q):
        out = ["BD% Rev"]
    if (
        "BD B/(W) Plan" in out
        and len(out) > 1
        and not re.search(r"plan|presupuesto|budget|desviaci|b/\(w\)", q, re.I)
    ):
        out = [
            m for m in out if m != "BD B/(W) Plan"
        ]  # «BD total y BD% sobre revenue» asks no plan: BD Plan = 0 must not hijack the answer (S200)
    if _ATTAINMENT.search(q) and "margin" not in fam and not (fam & {"b2b", "backlog", "missing"}):
        base = "Sales" if "sales" in fam and "revenue" not in fam else "Revenue"
        out = [f"{base} vs Plan %", f"{base} B/(W) Plan"]
    if "margin" in fam and not _AMOUNT_CUE.search(q) and ({"Contract CI", "CCI%"} & set(out)):
        if re.search(r"\bcci\b(?!\s*%)", q, re.I) and not re.search(r"margen|margin", q, re.I):
            out += [
                m for m in ("Contract CI", "CCI%") if m not in out
            ]  # «cuanto cci tiene grifols»: amount and rate
        elif _RATE_CUE.search(q):
            out = ["CCI%" if m == "Contract CI" else m for m in out]
    return list(dict.fromkeys(out))


# ---------------------------------------------------------------- the loaded period («este mes», bank baseline P6)
_CURRENT_PERIOD = re.compile(
    r"\beste\s+mes\b|\bmes\s+actual\b|\bactualmente\b|\bahora\s+mismo\b|\besta\s+carga\b|\bcierre\s+actual\b|\bdel\s+mes\b",
    re.I,
)
_CURRENT_YEAR = re.compile(
    r"\beste\s+a[ñn]o\b|\ba[ñn]o\s+en\s+curso\b|\beste\s+ejercicio\b|\bejercicio\s+(?:actual|en\s+curso)\b|\ba[ñn]o\s+fiscal\s+(?:actual|en\s+curso)\b",
    re.I,
)
_OTHER_PERIOD = re.compile(
    r"mes\s+(?:pasado|anterior)|a[ñn]o\s+(?:pasado|anterior)|\bytd\b|\bfy\s*2[0-69]\b|\bq[234]\b|pr[oó]ximo|"
    r"semana\s+pasada|hace\s+un|octubre|noviembre|diciembre|agosto|julio|junio|trimestre|\blfy\b|\bpy\b|\bprior\b",
    re.I,
)


def current_period_only(question: str) -> bool:
    """The question's only period words are «este mes» / «actual»: the LOADED close (Sep FY27), never another period."""
    q = question or ""
    if mentions_current_year(q):
        return not _OTHER_PERIOD.search(q)
    return bool(_CURRENT_PERIOD.search(q)) and not _OTHER_PERIOD.search(q)


def mentions_current_year(question: str) -> bool:
    """«ventas de este año»: the fiscal year in course. Sep FY27 is its FIRST month, so YTD = MTD (K-075): the loaded close
    answers it, and the answer SAYS so (qset S268: «sin dato para ese periodo»). Not for backlog, where «año en curso» is a
    metric (Current FY Backlog)."""
    q = question or ""
    return bool(_CURRENT_YEAR.search(q)) and not re.search(r"backlog|b2b|book[- ]to[- ]bill", q, re.I)


def drop_current_period_words(question: str) -> str:
    """«…tienen Revenue este mes?» -> «…tienen Revenue?»: the only period there is, so the planner never reads it as one."""
    if not current_period_only(question):
        return question
    rx = _CURRENT_YEAR if mentions_current_year(question) else _CURRENT_PERIOD
    return re.sub(r"\s{2,}", " ", rx.sub(" ", question)).replace(" ?", "?").strip()


# ---------------------------------------------------------------- «por qué» (bank baseline P5)
_WHY_Q = re.compile(
    r"\bpor\s*qu[eé]\b|\bqu[eé]\s+(?:explica|causa|provoca|motiva)|\ba\s+qu[eé]\s+se\s+debe|\bqu[eé]\s+depende\b|\bmotivo",
    re.I,
)
_GAP_WORDS = re.compile(
    r"\bplan\b|desviaci[oó]n|desv[ií]a|\bca[ií]da|por\s+debajo|no\s+llega|\bgap\b|b/\(w\)|presupuesto", re.I
)


def is_why_gap_question(question: str) -> bool:
    """«¿Por qué estamos por debajo del plan de Revenue?»: an EXPLANATION of a gap, never a list of the clients below
    plan (CG-10 answered with 15 clients and never said that 94,41 % of the gap is the small-accounts plan)."""
    q = question or ""
    return bool(_WHY_Q.search(q)) and bool(_GAP_WORDS.search(q)) and not wants_bw_variants(q)


# ---------------------------------------------------------------- thresholds and counts
_NUM = r"(\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:[.,]\d+)?)"
_BELOW = (
    r"(?:por\s+debajo\s+(?:de|del)|menor(?:es)?\s+(?:que|del|de|al|a)|inferior(?:es)?\s+(?:al|a|que|del|de)"
    r"|menos\s+(?:del|de)|\bbajo\b|<\s*=?)"
)
_ABOVE = (
    r"(?:por\s+encima\s+(?:de|del)|mayor(?:es)?\s+(?:que|del|de|al|a)|superior(?:es)?\s+(?:al|a|que|del|de)"
    r"|m[aá]s\s+(?:del|de)|sobre|(?:pasan|pasa|superan|supera|exceden|rebasan)\s+(?:del|de|el|los)|>\s*=?)"
)
_THRESHOLD = re.compile(
    rf"(?P<dir>{_BELOW}|{_ABOVE})\s*(?:de\s+|del\s+)?(?:un\s+)?(?P<num>[-−–]?\s*{_NUM})\s*(?P<unit>%|por\s*ciento|pp\b|puntos\s+porcentuales|k\s*[$€]|meses?\b)?",
    re.I,
)
_COUNT_Q = re.compile(
    r"\bcu[aá]nt[oa]s\b|\bn[uú]mero\s+de\b|\brecuento\b|\bcu[aá]l\s+es\s+el\s+n[uú]mero", re.I
)
_NOUNS = r"(?:clientes?|cuentas?|grupos?|clusters?|mm[- ]clusters?|sub-?cg|industrias?|carteras?|portfolios?)"
_COUNT_NOUN = re.compile(
    rf"\bcu[aá]nt[oa]s\s+(?:\w+\s+){{0,2}}?{_NOUNS}\b"
    r"|\bn[uú]mero\s+de\s+(?:clientes?|cuentas?)\b|\brecuento\s+de\s+(?:clientes?|cuentas?)\b"
    rf"|\b{_NOUNS}\b[^?]{{0,60}}\bcu[aá]nt[oa]s\b",  # «clientes con margen negativo, cuántos y cuáles»
    re.I,
)
_PLAN_WORDS_Q = re.compile(
    r"\b(?:frente\s+al?|vs\.?|contra|respecto\s+(?:a|al))\s+(?:el\s+|su\s+)?(?:plan|presupuesto)\b|b/\(w\)",
    re.I,
)
_CLIENT_NOUN = re.compile(r"\bclientes?\b|\bcuentas?\b", re.I)
_ZERO = re.compile(
    r"\b(?:a|en)\s+cero\b|\b(?:revenue|sales|ventas|ingresos|backlog)\s+(?:a\s+|en\s+)?(?:cero|0)\b"
    r"|\bcon\s+(?:revenue|sales|ventas|ingresos|backlog)\s+(?:a\s+|en\s+)?(?:cero|0)\b|\bsin\s+(?:revenue|sales|ventas|ingresos|backlog)\b"
    r"|\bno\s+(?:tienen|tiene|registran|han\s+facturado|facturan)\s+(?:nada\s+de\s+)?(?:revenue|sales|ventas|ingresos|backlog)\b",
    re.I,
)
_SOMETHING = re.compile(
    r"que\s+tengan?\s+algo|con\s+algo\s+de\s+(?:revenue|sales|ventas|ingresos)|distinto\s+de\s+cero", re.I
)
_LFY_DOWN = re.compile(
    r"\b(?:bajan|baja|caen|cae|decrecen|descienden|pierden|retroceden|ceden|empeoran)\b", re.I
)
_LFY_UP = re.compile(r"\b(?:crecen|crece|suben|sube|aumentan|ganan|mejoran|avanzan)\b", re.I)
_NOT_A_THRESHOLD_NOUN = re.compile(
    r"\s*(?:clientes|cuentas|veces|a[ñn]os|d[ií]as|semanas|grupos|sub-?cg)\b", re.I
)
_PLAN_WORD = r"(?:al\s+|el\s+|su\s+|del\s+)?plan"
_BELOW_PLAN = re.compile(
    rf"(?:por\s+debajo|bajo)\s+(?:de\s+|del\s+)?(?:su\s+|el\s+)?plan"
    rf"|menos\s+que\s+(?:el\s+|su\s+)?plan"
    rf"|no\s+(?:alcanzan|llegan|cumplen|logran|consiguen|superan)\s+(?:a\s+|con\s+)?{_PLAN_WORD}"
    rf"|incumpl\w+\s+(?:con\s+)?{_PLAN_WORD}"
    rf"|sin\s+cumplir\s+(?:con\s+)?{_PLAN_WORD}|por\s+debajo\s+de\s+plan",
    re.I,
)
_ABOVE_PLAN_ONLY = re.compile(
    rf"(?:por\s+encima|sobre)\s+(?:de[l]?\s+)?(?:su\s+|el\s+)?plan"
    rf"|(?<!no\s)(?:superan|sobrepasan|alcanzan|llegan|cumplen|sobrecumpl\w+)\s+(?:a\s+|con\s+)?{_PLAN_WORD}",
    re.I,
)
_SIGN = re.compile(
    r"(?P<fam>missing\s+rev\w*|revenue|ingresos|rev|margen|cci|sales|ventas|backlog)\s+(?P<sgn>positiv[oa]s?|negativ[oa]s?)",
    re.I,
)
_HAS = re.compile(
    r"(?:tienen|tiene|con|hay|registran|presentan)\s+(?:alg[uú]n\s+|alguna\s+)?(?P<fam>missing\s+rev\w*|revenue|ingresos|backlog|sales|ventas)\b",
    re.I,
)
_CURRENT_FY = re.compile(
    r"a[ñn]o\s+en\s+curso|current\s+fy|ejercicio\s+(?:en\s+curso|actual)|a[ñn]o\s+actual", re.I
)


def _to_float(s: str) -> float:
    """es-ES numbers: «1.000» = 1000 (thousands), «0,5» = 0.5, «1.000,5» = 1000.5, «0.5» = 0.5; a leading − / - signs it."""
    s = s.strip()
    if s[:1] in "-−–":
        return -_to_float(s[1:])
    if "." in s and "," in s:
        s = s.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(?:\.\d{3})+", s):
        s = s.replace(".", "")
    else:
        s = s.replace(",", ".")
    return float(s)


def _ratio_value(num: str, pct: str | None) -> float:
    """Ratio metrics: «0,5» is the ratio Sales/Revenue (= 50 %); «50 %» / «50» is a percentage; «0,5 %» is literal."""
    v = _to_float(num)
    if pct:
        return v / 100
    return v if v <= 5 else v / 100  # a bare number above 5 can only be a percentage


def backlog_metric(question: str) -> str:
    """«backlog» without more = Total Backlog; «del año en curso» / «Current FY» = Current FY Backlog."""
    return "Current FY Backlog" if _CURRENT_FY.search(question or "") else "Total Backlog"


def _additive_metric(fam: set[str], question: str) -> str | None:
    """The additive k$ metric a threshold / count applies to (priority: Missing Rev, backlog, Sales, Revenue)."""
    if "missing" in fam:
        return "Missing Revenues"
    if "backlog" in fam:
        return backlog_metric(question)
    if "sales" in fam and "revenue" not in fam:
        return "Sales"
    if "revenue" in fam:
        return "Revenue"
    return None


def _threshold_condition(
    m: re.Match[str], before: str, after: str, whole: str, count: bool
) -> Condition | None:
    unit = re.sub(r"\s+", "", (m.group("unit") or "")).casefold()
    if unit.startswith("puntosporcentuales"):
        unit = "pp"
    if _NOT_A_THRESHOLD_NOUN.match(after[:20]) and not unit:
        return None
    op = "<" if re.match(_BELOW, m.group("dir"), re.I) else ">"
    fam = question_families(before) or question_families(after) or question_families(whole)
    num = m.group("num")
    if unit.startswith("mes"):
        return Condition(metric="Backlog Months", op=op, value=_to_float(num), count=count)
    if "b2b" in fam:
        return Condition(
            metric="B2B",
            op=op,
            value=_ratio_value(num, unit if unit in ("%", "porciento") else None),
            count=count,
        )
    if "margin" in fam:
        if unit == "pp" or (unit in ("%", "porciento") and _PLAN_WORDS_Q.search(whole)):
            # «CCI% frente a plan inferior a −2 pp»: the deviation vs plan in points (fraction), not the margin level
            if _PLAN_WORDS_Q.search(whole):
                return Condition(metric="CCI% B/(W) Plan", op=op, value=_to_float(num) / 100, count=count)
        if unit in ("%", "porciento", "pp"):
            return Condition(metric="CCI%", op=op, value=_to_float(num) / 100, count=count)
        if unit in ("k$", "k€"):
            return Condition(metric="Contract CI", op=op, value=_to_float(num), count=count)
        return None
    if unit in ("%", "porciento"):
        return None  # a share of an additive metric is not a row threshold
    metric = _additive_metric(fam, whole)
    return Condition(metric=metric, op=op, value=_to_float(num), count=count) if metric else None


def _plan_condition(question: str, fam: set[str], count: bool) -> Condition | None:
    below = _BELOW_PLAN.search(question)
    above = None if below else _ABOVE_PLAN_ONLY.search(question)
    if not (below or above):
        return None
    op = "<" if below else ">"
    if "margin" in fam:
        return Condition(metric="CCI% B/(W) Plan", op=op, value=0.0, count=count)
    if "sales" in fam and "revenue" not in fam:
        return Condition(metric="Sales B/(W) Plan", op=op, value=0.0, count=count)
    if "revenue" in fam or not (fam - {"revenue"}):
        return Condition(
            metric="Revenue B/(W) Plan", op=op, value=0.0, count=count
        )  # «el plan» alone = Revenue
    return None


def conditions(question: str) -> list[Condition]:
    """Every row condition stated in the question, in ENGINE units (several = a compound condition, v3)."""
    q = question or ""
    if is_why_gap_question(q):
        return []  # «¿por qué estamos por debajo del plan?» is an explanation, not a condition to count
    fam = question_families(q)
    count = bool(_COUNT_Q.search(q))
    out: list[Condition] = []
    plan_c = _plan_condition(q, fam, count)
    if plan_c is not None:
        out.append(plan_c)
    ms = list(_THRESHOLD.finditer(q))
    for i, m in enumerate(ms):
        lo = ms[i - 1].end() if i else 0
        hi = ms[i + 1].start() if i + 1 < len(ms) else len(q)
        before, after = q[max(lo, m.start() - 70) : m.start()], q[m.end() : min(hi, m.end() + 30)]
        c = _threshold_condition(m, before, after, q, count)
        if c is not None:
            out.append(c)
    if out or wants_backlog_months(q):
        return out
    if (lfy := _lfy_predicate(q, count)) is not None:
        return [lfy]
    if not count or not _COUNT_NOUN.search(q):
        if _SOMETHING.search(q) and (metric := _additive_metric(fam, q)):
            # «los 5 con menos Revenue (que tengan algo)»: «algo» = visible activity, at least 1 k$ (a few cents is a residue)
            return [Condition(metric=metric, op=">=", value=SOMETHING_MIN_K, count=False)]
        return out
    if _ZERO.search(q) and (metric := _additive_metric(fam, q)):
        return [Condition(metric=metric, op="==", value=0.0, count=True)]  # «clientes a cero de Revenue»
    sg = _SIGN.search(q)  # «clientes con Revenue positivo», «con margen negativo»
    if sg:
        f = question_families(sg.group("fam"))
        neg = sg.group("sgn").casefold().startswith("neg")
        if "margin" in f:
            return [Condition(metric="CCI%", op="<" if neg else ">", value=0.0, count=True)]
        metric = _additive_metric(f, q)
        return [Condition(metric=metric, op="<" if neg else ">", value=0.0, count=True)] if metric else []
    has = _HAS.search(q)  # «clientes con Missing Revenue» = Missing Revenues > 0
    if has:
        metric = _additive_metric(question_families(has.group("fam")), q)
        return [Condition(metric=metric, op=">", value=0.0, count=True)] if metric else []
    return out


SOMETHING_MIN_K = 1.0
_SMALLEST = re.compile(r"\b(?:menos|menor(?:es)?|m[ií]nimo|peor(?:es)?|m[aá]s\s+(?:bajo|peque[ñn]o))\b", re.I)


def wants_smallest_with_something(question: str) -> int | None:
    """«Los 5 clientes con menos Revenue (que tengan algo)»: the N smallest NON-ZERO (positive) values, ascending. Returns
    N when the question has that shape, else None (a normal threshold lists every member)."""
    q = question or ""
    if _SOMETHING.search(q) and _SMALLEST.search(q):
        return count_in(q) or 5
    return None


def _lfy_predicate(q: str, count: bool) -> Condition | None:
    """«Cuántos clientes bajan vs año pasado» / «qué clientes crecen frente al año pasado»: the clients whose Restated is
    below / above Prior Year (Revenue B/(W) LFY < 0 / > 0, k€); «GILC negativo» is the rate."""
    from app.agents.consulta.v2 import guards as G

    if not _CLIENT_NOUN.search(q) or not (G.is_lfy_comparison(q) or re.search(r"\bgilc\b", q, re.I)):
        return None
    down, up = bool(_LFY_DOWN.search(q)), bool(_LFY_UP.search(q))
    neg = re.search(r"\bgilc\b[^?]{0,20}negativ|negativ[oa]s?\s+(?:en\s+)?gilc", q, re.I)
    pos = re.search(r"\bgilc\b[^?]{0,20}positiv|positiv[oa]s?\s+(?:en\s+)?gilc", q, re.I)
    if down == up and not (neg or pos):
        return None
    below = bool(neg) or (down and not up)
    pct = re.search(r"(?:m[aá]s\s+de|por\s+(?:encima|debajo)\s+de|>|<)\s*(\d+(?:[.,]\d+)?)\s*%", q, re.I)
    sales = bool(re.search(r"\bsales\b|\bventas\b", q, re.I)) and not re.search(
        r"\brevenue\b|\bingresos\b", q, re.I
    )
    base = "Sales" if sales else "Revenue"
    metric = (f"{'Sales' if sales else 'Rev'} GILC%") if (neg or pos or pct) else f"{base} B/(W) LFY"
    value = (
        (-1 if below else 1) * _to_float(pct.group(1)) / 100 if pct else 0.0
    )  # «caen más de 10 %» = GILC% < −10 %
    return Condition(metric=metric, op="<" if below else ">", value=value, count=count)


def has_lfy_predicate(question: str) -> bool:
    """«Cuántos clientes bajan vs año pasado»: a condition over the clients, not the vs-LFY value of the perimeter."""
    return _lfy_predicate(question or "", False) is not None


def parse_condition(question: str) -> Condition | None:
    """The ONE row condition stated in the question, in ENGINE units, or None (none, or compound: see `conditions`)."""
    cs = conditions(question)
    return cs[0] if len(cs) == 1 else None


def is_compound_condition(question: str) -> bool:
    """«B2B menor que 0,5 y menos de 6 meses de backlog»: two conditions at once. The engine evaluates one condition
    per ranking; AND / OR of conditions is the QPL `condition` list of v3 (ADR-0038), so v2 says so honestly."""
    cs = conditions(question)
    return len({(c.metric, c.op, c.value) for c in cs}) >= 2


def meets(op: str, value: float | None, threshold: float) -> bool:
    if value is None:
        return False
    if op == "==":
        return abs(value - threshold) < 0.005
    return {
        "<": value < threshold,
        "<=": value <= threshold,
        ">": value > threshold,
        ">=": value >= threshold,
    }[op]


def condition_text(c: Condition) -> str:
    """The condition in the user's words, deterministic (figures are shown by the caller as facts)."""
    return f"{c.metric} {c.op} {c.value:g}"


# ---------------------------------------------------------------- alert severity, scope-less status questions (round 5)
_SEV = re.compile(
    r"\b(?:solo|s[oó]lo|solamente|[uú]nicamente)\b[^?]{0,30}\b(alerta|revisar)\b|\bseveridad\s+(alerta|revisar)\b|\bde\s+severidad\s+(alerta|revisar)\b",
    re.I,
)


def severity_in(question: str) -> str | None:
    """«solo las de severidad ALERTA» / «solo las que están en REVISAR»: the severity band the alert list is restricted to."""
    m = _SEV.search(question or "")
    return next(g for g in m.groups() if g).upper() if m else None


_SCOPELESS = re.compile(
    r"^\s*¿?\s*(?:c[oó]mo\s+(?:va|vamos|andamos|est[aá]\s+todo|estamos)|qu[eé]\s+tal\s+(?:va|vamos))\s*[?.!]*\s*$"
    r"|estoy\s+perdid[oa]|no\s+s[eé]\s+por\s+d[oó]nde\s+empezar",
    re.I,
)


def is_scopeless_status(question: str) -> bool:
    """«¿cómo va?», «estoy perdido, qué hago»: no metric and no perimeter. The answer is the whole close and SAYS it assumed so."""
    return bool(_SCOPELESS.search(question or ""))


_RECONCILIATION = re.compile(
    r"\bcuadr\w+|\bconcilia\w*|\breconcilia\w*|\bcoincid\w+\s+con\s+el\s+prd|\bhojas?\b[^.?]{0,40}\b(?:100|cien|no\s+(?:llegan|cuadran))"
    r"|\bdiferencias?\s+(?:con|frente\s+a|respecto\s+(?:a|al))\s+(?:el\s+)?(?:prd|oficial)",
    re.I,
)
_PRD_WORD = re.compile(r"\bprd\b|\boficial\b|\bhojas?\b|\bportal\b", re.I)


def is_reconciliation_question(question: str) -> bool:
    """«¿cuadra el portal con el PRD oficial?», «¿qué hojas no llegan al 100?»: the reconciliation report is catalog
    knowledge (config/reconcile.yaml, /reconciliation), so it is never out of scope or «sin fuente»."""
    q = question or ""
    return bool(_RECONCILIATION.search(q) and _PRD_WORD.search(q))
