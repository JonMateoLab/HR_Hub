"""Comparison of two NAMED perimeters («¿Consumer o Pharma?», «NS frente a JMP», «MM vs Top Client», «¿cuál de los dos
va peor?»), planned deterministically (round 3, qset P3). The LLM planner turned «X o Y» into `filters[X]` + a group_by
of the dimension, so Y was «no hay dato» and the writer named a winner it had never seen. Here BOTH perimeters are
planned (`Plan.versus`), each is aggregated with the same metrics, and the analyzer shows both values, the difference
and the winner (higher is better; «peor» asks for the lower).

A side is a Responsable block (NS, JMP...), an industry word (Sub-CG), Mid Market, Top Client, a cluster label or a
client (aliases resolved by the engine). Exactly two sides joined by «o / vs / frente a / contra / compara…» make a
pair; anything else is left to the planner.

TRACE: REQ FR-11 (TDS §7); ADR-0025; qset 2026-10-28 TRIAGE P3 (S218 S209 S216 S211 S221 S217 M20.T3-T4)
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from app.agents.consulta import catalog as C
from app.agents.consulta.semantic import fold, load_semantic_layer
from app.agents.consulta.v2 import blocks as B
from app.agents.consulta.v2 import guards as G
from app.agents.consulta.v2 import rules as R
from app.analysis.contracts import Perimeter, Plan
from app.analysis.data_access import DataAccess, DataError

CLIENT_DIM = "Master Client Level 1 Name"
_MM = re.compile(r"(?<![\w/])mm(?![\w/-])|mid[\s-]*market", re.I)
_TOP = re.compile(r"top[\s-]*clients?", re.I)
_CUE_WORDS = re.compile(
    r"\bo\b|\bu\b|\bvs\.?(?=\W|$)|versus|frente\s+a|contra|compar\w+|\bmejor\b|\bpeor\b|\bdiferencia\b|\bentre\b|\bmás\s+que\b",
    re.I,
)
_LINK = re.compile(
    r"^[\s,;:]*(?:(?:o|u|vs\.?|versus|frente\s+a|contra|comparad[oa]s?\s+con|respecto\s+(?:a|de)|que|y|e|con)\s+)?"
    r"(?:el\s+|la\s+|los\s+|las\s+|de\s+|del\s+)?$",
    re.I,
)
_WORSE = re.compile(
    r"\bpeor\b|\bmenos\b|\bcae\s+m[aá]s\b|\bm[aá]s\s+(?:flojo|bajo|d[eé]bil)\b|\bperor\b", re.I
)
_WHICH_TWO = re.compile(
    r"^\s*¿?\s*(?:y\s+)?qui[eé]n\s+(?:cumple|va|lo\s+hace|rinde|est[aá]|sale|queda)\s+(?:mejor|peor)\b|"
    r"\bcu[aá]l\s+(?:es\s+)?(?:(?:el|la)\s+(?:m[aá]s\s+)?\w+\s+)?de\s+(?:los|las)\s+dos\b|\bcu[aá]l\s+de\s+ambos\b|\bentre\s+(?:los|las)\s+dos\b|\bde\s+(?:los|las)\s+dos\b",
    re.I,
)
_PLAN_WORDS = re.compile(r"plan|presupuesto|budget|desviaci[oó]n|b/\(w\)", re.I)


@dataclass
class Mention:
    start: int
    end: int
    perimeter: Perimeter
    kind: str  # block | industry | mm | top | cluster | client
    extra: dict[str, Any] = field(default_factory=dict)


def side_label(per: Perimeter) -> str:
    """«NS», «LS», «Mid Market», «Consumer», «AIRBUS GROUP»: how the answer names a side."""
    if per.block:
        return per.block
    parts = []
    for k, v in per.filters.items():
        vals = [C.label_display(x) for x in (v if isinstance(v, list) else [v])]
        if C.resolve_dimension(k) == "Segment" and vals == ["MM-PRD"]:
            parts.append("Mid Market")
        elif C.resolve_dimension(k) == "Segment" and vals == ["Top Client"]:
            parts.append("Top Client")
        else:
            parts.append("/".join(vals))
    return " · ".join(parts) or "todo el cierre"


def _block_perimeter(code: str, data: DataAccess) -> Perimeter:
    return Perimeter(block=code, filters=B.apply_block(code, {}, data))


def _overlaps(a: tuple[int, int], taken: list[Mention]) -> bool:
    return any(a[0] < m.end and m.start < a[1] for m in taken)


def _word_spans(folded: str, word: str) -> list[tuple[int, int]]:
    return [m.span() for m in re.finditer(rf"(?<![\w/&]){re.escape(word)}(?![\w/&])", folded)]


def _mentions(question: str, data: DataAccess) -> list[Mention]:
    """Named perimeters of the question, left to right, longest span first on overlaps."""
    out: list[Mention] = []
    q = question or ""
    codes = B.codes()
    alt = "|".join(re.escape(c) for c in codes)
    # blocks: UPPERCASE anywhere; any case between two codes («ns frente a jmp»)
    for m in re.finditer(rf"(?<![\w/])({alt})(?![\w/])", q):
        out.append(Mention(m.start(), m.end(), _block_perimeter(m.group(1), data), "block"))
    for m in re.finditer(
        rf"(?<![\w/])({alt})\s+(?:vs\.?|versus|frente\s+a|contra|o)\s+({alt})(?![\w/])", q, re.I
    ):
        for g in (1, 2):
            code = B.parse_block(m.group(g))
            if code and not _overlaps(m.span(g), out):
                out.append(Mention(m.start(g), m.end(g), _block_perimeter(code, data), "block"))
    # Top Client / Mid Market
    for m in _TOP.finditer(q):
        if not _overlaps(m.span(), out):
            out.append(Mention(m.start(), m.end(), Perimeter(filters={"Sub-CG": "Top Client"}), "top"))
    for m in _MM.finditer(q):
        if not _overlaps(m.span(), out):
            out.append(Mention(m.start(), m.end(), Perimeter(filters={"Segment": "MM-PRD"}), "mm"))
    # industry words (Sub-CG) and cluster labels: folded text, same offsets as the question (fold keeps the length)
    f = fold(q)
    if len(f) != len(q):
        f = q.casefold()
    cands: list[Mention] = []
    for word, hit in load_semantic_layer().industry_word_map().items():
        if isinstance(hit, list):
            continue
        for s, e in _word_spans(f, word):
            cands.append(Mention(s, e, Perimeter(filters={"Sub-CG": hit}), "industry"))
    # Service Dimension labels («Technology Services frente a Operations», qset S220): multi-letter English names, safe as words
    try:
        dimension_labels = list(data.dimension_values("Service Dimension", 100))  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001  (a data access without that column simply has no such mentions)
        dimension_labels = []
    for lab in dimension_labels:
        if (
            C.label_display(lab) != lab
            or "peque" in fold(lab)
            or fold(lab) in ("n/a", "not assigned", "(vacío)")
        ):
            continue
        for s, e in _word_spans(f, fold(lab)):
            cands.append(Mention(s, e, Perimeter(filters={"Service Dimension": lab}), "dimension"))
    cluster_word = bool(re.search(r"\bclusters?\b", f))
    clusters = [
        x for x in data.dimension_values("Cluster", 100) if C.label_display(x) == x and "peque" not in fold(x)
    ]  # type: ignore[attr-defined]
    for lab in clusters:
        for s, e in _word_spans(f, fold(lab)):
            if lab == "Top Client" and not cluster_word:
                continue
            cands.append(Mention(s, e, Perimeter(filters={"Cluster": lab}), "cluster"))
    for c in sorted(
        cands, key=lambda c: (-(c.end - c.start), c.kind != ("cluster" if cluster_word else "industry"))
    ):
        if not _overlaps((c.start, c.end), out):
            out.append(c)
    # a cluster inside Mid Market is the MM-Cluster node (K-059): the «Mid Market» word qualifies it, it is no side
    if any(m.kind == "cluster" for m in out) and any(m.kind == "mm" for m in out):
        mm_labels = {fold(x) for x in data.dimension_values("MM-Cluster", 100)}  # type: ignore[attr-defined]
        out = [m for m in out if m.kind != "mm"]
        for m in out:
            if m.kind == "cluster" and fold(m.perimeter.filters["Cluster"]) in mm_labels:  # type: ignore[arg-type]
                m.perimeter = Perimeter(
                    filters={"Segment": "MM-PRD", "MM-Cluster": m.perimeter.filters["Cluster"]}
                )
    out.sort(key=lambda m: m.start)
    if len(out) < 2:
        out = _client_mentions(question, data, out)
    return out


_TOKEN = re.compile(r"[\wÁÉÍÓÚÜÑáéíóúüñ&.\-]+")


def _client_mentions(question: str, data: DataAccess, found: list[Mention]) -> list[Mention]:
    """«¿ECI o Inditex crece más…?»: the words next to «o / vs / frente a / contra» that resolve to a client of the close."""
    if found:
        return found
    m = re.search(r"\s(?:o|vs\.?|versus|frente\s+a|contra)\s", question or "", re.I)
    if not m:
        return found
    left = _TOKEN.findall(question[: m.start()])[-3:]
    right = _TOKEN.findall(question[m.end() :])[:3]
    metric_words = {
        fold(w)
        for w in ("revenue", "sales", "cci", "margen", "backlog", "plan", "mes", "año", "cliente", "cuenta")
    }

    def resolve(tokens: list[str], from_left: bool) -> tuple[str, str] | None:
        for n in range(len(tokens), 0, -1):
            chunk = tokens[-n:] if from_left else tokens[:n]
            text = " ".join(chunk).strip("¿?¡!.,;:")
            if not text or any(fold(w) in metric_words for w in re.findall(r"\w+", text)):
                continue
            try:
                got = data.canonical_filters({CLIENT_DIM: text})
            except (DataError, C.ToolError):
                continue
            val = got.get(CLIENT_DIM) if isinstance(got, dict) else None
            if val:
                return text, val if isinstance(val, str) else val[0]
        return None

    a, b = resolve(left, True), resolve(right, False)
    if a is None or b is None or a[1] == b[1]:
        return found
    return [
        Mention(0, m.start(), Perimeter(filters={CLIENT_DIM: a[1]}), "client"),
        Mention(m.end(), len(question), Perimeter(filters={CLIENT_DIM: b[1]}), "client"),
    ]


def worse_wanted(question: str) -> bool:
    q = question or ""
    if re.search(r"\bmejor\b", q, re.I) and re.search(r"\bpeor\b", q, re.I):
        return False  # «¿va mejor o peor?» is neutral: say who is ahead
    return bool(_WORSE.search(q))


def pair_metrics(question: str, prev_metrics: Sequence[str] | None = None) -> list[str]:
    """The metric(s) a pair question compares: the one it names (vs plan when plan words appear, vs LFY on a year
    question), else Revenue vs plan («va mejor» = against the plan)."""
    fam = R.question_families(question)
    if (
        re.search(r"\bgilc\b", question or "", re.I) and "margin" not in fam
    ):  # «LS vs I&S en GILC de revenue»: the rate, not the level (S219)
        return [R.lfy_metrics(question, list(prev_metrics or []))[1]]
    named = G.requested_metrics(question)
    if len(named) >= 2 and not G.is_lfy_comparison(
        question
    ):  # «Airbus vs Amadeus: revenue y margen»: every metric named (S212)
        plan_words = bool(_PLAN_WORDS.search(question))
        out: list[str] = []
        for m in named:
            fam_m = R.metric_family(m)
            if plan_words and fam_m in ("revenue", "sales"):
                m = f"{m} B/(W) Plan"
            elif plan_words and fam_m == "margin":
                m = "CCI% B/(W) Plan"
            elif fam_m == "margin":
                m = "CCI%"
            out.append(m)
        return list(dict.fromkeys(out))
    if G.is_lfy_comparison(question):
        if "margin" in fam:
            return ["CCI% B/(W) LFY"]
        base, gilc = R.lfy_metrics(question, list(prev_metrics or []))
        return [f"{base} B/(W) LFY", gilc]
    if "margin" in fam:
        return (
            ["CCI% B/(W) Plan"] if _PLAN_WORDS.search(question) else ["CCI%"]
        )  # «Pharma comparado con MedTech en margen»: the levels (S213)
    if fam & {"b2b", "backlog", "missing"}:
        named = [m for m in G.requested_metrics(question)]
        return named[:1] or ["Revenue"]
    base = "Sales" if "sales" in fam and "revenue" not in fam else "Revenue"
    if not fam and prev_metrics:
        base = "Sales" if R.plan_families(list(prev_metrics)) == {"sales"} else "Revenue"
    return [f"{base} B/(W) Plan"] if (_PLAN_WORDS.search(question) or not fam) else [base]


def pair_plan(question: str, sides: list[Perimeter], metrics: list[str], data: DataAccess) -> Plan | None:
    from app.agents.consulta.v2.planner import PlanError, validate_plan

    plan = Plan(
        intent="comparacion", metrics=metrics, versus=sides,
        order="asc" if worse_wanted(question) else "desc",
    )  # fmt: skip
    try:
        return validate_plan(plan.model_dump(), question, data)
    except PlanError:
        return None


def resolve_pair(question: str, data: DataAccess) -> Plan | None:
    """The pair plan of a «X o Y» question, or None when it does not name exactly two perimeters."""
    q = question or ""
    if not _CUE_WORDS.search(q) or R.is_action_question(q):
        return None
    try:
        ms = _mentions(q, data)
    except (DataError, C.ToolError):
        return None
    if len(ms) != 2:
        return None
    a, b = ms
    if a.perimeter == b.perimeter or not _LINK.match(q[a.end : b.start]):
        return None
    if re.match(r"^[\s,;:]*y\s*$", q[a.end : b.start], re.I) and not re.search(
        r"compar|diferencia|entre|mejor|peor", q, re.I
    ):
        return None
    return pair_plan(q, [a.perimeter, b.perimeter], pair_metrics(q), data)


def resolve_which_of_two(question: str, history: Sequence[Any] | None, data: DataAccess) -> Plan | None:
    """«¿cuál de los dos va peor frente a plan?» after two answers about two perimeters: those two, compared."""
    from app.agents.consulta.v2 import followup as FU

    if not _WHICH_TWO.search(question or "") or not history:
        return None
    last = FU.prev_plan_of(history)
    if last is not None and last.intent == "comparacion" and last.versus and len(last.versus) == 2:
        # the previous answer IS the pair: who is ahead on it (the same two perimeters and metrics)
        return last.model_copy(update={"order": "asc" if worse_wanted(question) else "desc", "follow_up_of": "previa"})
    if len(history) < 2:
        return None
    before = FU.prev_plan_of(history[:-1])
    if last is None or before is None or last.versus or before.versus:
        return None
    sides = [Perimeter(block=p.perimeter.block, filters=dict(p.perimeter.filters)) for p in (before, last)]
    if any(not (s.block or s.filters) for s in sides) or sides[0] == sides[1]:
        return None
    if (
        last.intent == "alertas" and before.intent == "alertas"
    ):  # two alert answers: the graver ALERT, not a Revenue pair (M08.T3)
        return Plan(intent="alertas", versus=sides, follow_up_of="previa")
    if "alertas" in (last.intent, before.intent):
        return None
    return pair_plan(question, sides, pair_metrics(question, last.metrics), data)


_ALL_BLOCKS = re.compile(
    r"\b(?:(?:los|las)\s+)?(?:(?P<n>\w+)\s+|todos\s+(?:los\s+)?)bloques\b|\b(?:los\s+)?bloques\s+de\s+responsable\b", re.I
)
_RANK_CUE = re.compile(
    r"\bord[eé]na|\bran(?:king|kea)|\bclasif|de\s+(?:mejor|mayor|peor|menor)\s+a\s+(?:peor|menor|mejor|mayor)|\bqu[eé]\s+bloque", re.I
)
_NUMBER_WORDS = {"dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7, "ocho": 8, "nueve": 9}


def resolve_block_ranking(question: str, data: DataAccess) -> Plan | None:
    """«Ordena los siete bloques por desviación de revenue contra plan, de mejor a peor»: every Responsable block ranked on a
    metric (blocks are Sub-Ind sets, not a dimension, so each is aggregated alone: Plan.versus with N sides)."""
    from app.agents.consulta.v2 import followup as FU

    q = question or ""
    m = _ALL_BLOCKS.search(q)
    if m is None or not _RANK_CUE.search(q):
        return None
    codes = B.codes()
    n = m.group("n")
    if n and fold(n) in _NUMBER_WORDS and _NUMBER_WORDS[fold(n)] != len(codes):
        return None
    if n and fold(n).isdigit() and int(n) != len(codes):
        return None
    metrics = pair_metrics(q)
    if re.search(r"\ben\s+%|\bporcentaj|\bporcentual|\bpct\b", q, re.I):
        base = "Sales" if "Sales" in metrics[0] else "Revenue"
        if metrics[0].endswith("B/(W) Plan") and base in ("Revenue", "Sales"):
            metrics = [f"{base} vs Plan %", metrics[0]]
    sides = [_block_perimeter(c, data) for c in codes]
    plan = Plan(
        intent="comparacion", metrics=metrics, versus=sides, order=FU._words_order(q, metrics[0]) or "desc"
    )  # fmt: skip
    from app.agents.consulta.v2.planner import PlanError, validate_plan

    try:
        return validate_plan(plan.model_dump(), q, data)
    except PlanError:
        return None
