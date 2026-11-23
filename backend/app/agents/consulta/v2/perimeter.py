"""Deterministic perimeter statement + industry-word normalisation + friendly "too complex" message.

The pipeline (never the LLM) states the perimeter of EVERY data answer from the validated Plan:
«Perímetro: Sub-CG = LS · Sep FY27 (mes)», and stamps the same text as `subtitle` on each component.

Industry words (Life Sciences, Retail, Travel...) are Sub-CG values, as in the portal lenses; the PRD fields
Industry / Industry Segment / Ind are used only when the user names the field (review 2026-10-27, A2).

TRACE: REQ FR-11 (TDS §7); review 2026-10-27 A2, A5; ADR-0025
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any

from app.agents.consulta import catalog as C
from app.agents.consulta.semantic import fold, load_semantic_layer
from app.agents.consulta.v2 import blocks as B
from app.analysis.contracts import DATA_INTENTS, Filters, Plan

PRD_INDUSTRY_FIELDS = frozenset({"Industry", "Industry Segment", "Ind", "Industry oficial"})
_FIELD_MENTION = re.compile(
    r"industry segment|segmento industrial|campo industry|industry field|industry oficial|"
    r"industria oficial|industria prd|campo ind\b|\bind\b"
)


def field_named_explicitly(question: str) -> bool:
    """True when the user names the PRD field («Industry segment», «campo Industry»)."""
    return bool(_FIELD_MENTION.search(fold(question)))


def _as_list(v: Any) -> list[str]:
    return [str(x) for x in v] if isinstance(v, list) else [str(v)]


def _map_words(vals: list[str]) -> list[str] | None:
    """Every value mapped to Sub-CG values, or None when any value is not an industry word."""
    words = load_semantic_layer().industry_word_map()
    out: list[str] = []
    for v in vals:
        hit = words.get(fold(v))
        if hit is None:
            return None
        out += hit if isinstance(hit, list) else [hit]
    return list(dict.fromkeys(out))


# "separa / aparte / excluye / sin las pequeñas cuentas" asks for the SPLIT (the bridge always does it), never a filter
_SPLIT_SMALL = re.compile(
    r"\b(separa\w*|aparte|excluy\w*|sin|quita\w*|distingu\w*)\b[^.?!]{0,30}peque[ñn]as cuentas", re.I
)


def drop_small_accounts_split_filter(filters: Filters, question: str) -> Filters:
    """Golden Q12: "Separa las pequeñas cuentas" was planned as `Sub-CG = 0`, answering about the bucket only."""
    if not _SPLIT_SMALL.search(question or ""):
        return filters
    out: Filters = {}
    for k, v in (filters or {}).items():
        vals = _as_list(v)
        if (
            _is_sub_cg(k)
            and vals
            and all(str(x).strip() in ("0", "Pequeñas cuentas (sin cliente)") for x in vals)
        ):
            continue
        out[k] = v
    return out


def drop_small_accounts_filter(filters: Filters) -> Filters:
    """The same filters without a Sub-CG «0» value: the bridge separates the small accounts itself."""
    out: Filters = {}
    for k, v in (filters or {}).items():
        vals = _as_list(v)
        small = ("0", "Pequeñas cuentas (sin cliente)", "Not Assigned")
        if (
            (_is_sub_cg(k) or _canon(k) in ("Sub-Ind", CLIENT_DIM))
            and vals
            and all(str(x).strip() in small for x in vals)
        ):
            continue  # the bucket on any hierarchy (Sub-CG, Sub-Ind or the client «0»): the inverse of «sin pequeñas cuentas» (S190)
        out[k] = v
    return out


SMALL_LABELS = ("0", "Pequeñas cuentas (sin cliente)", "(vacío)")


def exclude_small_accounts(filters: Filters, data: Any) -> tuple[Filters, bool]:
    """«sin pequeñas cuentas»: every Sub-CG but the bucket «0» (the engine has no negative filter). A Sub-CG the user
    already named stays as it is (it excludes the bucket by itself); a Sub-CG «0» filter is the inverse of the ask and
    goes away (qset S095: «sin contar pequeñas cuentas» was planned as Sub-Ind = 0)."""
    base = drop_small_accounts_filter(filters)
    if any(_is_sub_cg(k) for k in base):
        return base, False
    fn = getattr(data, "dimension_values", None)
    if fn is None:
        return base, False
    try:
        vals = [v for v in fn("Sub-CG", 100) if v not in SMALL_LABELS]
    except Exception:  # noqa: BLE001
        return base, False
    if not vals:
        return base, False
    return {**base, "Sub-CG": vals}, True


def normalize_industry_filters(filters: Filters, question: str) -> Filters:
    """Industry words -> Sub-CG, consistently with the lenses.

    - `Sub-CG = "Life Sciences"` -> `Sub-CG = LS` (the planner wrote the word instead of the code).
    - `Industry / Industry Segment / Ind = <industry word>` -> `Sub-CG = <code>` UNLESS the user named the field.
    A different Sub-CG already present (e.g. Top Client) is never overwritten: both filters stay as the planner wrote.
    """
    explicit = field_named_explicitly(question)
    out: Filters = {}
    remap: dict[str, list[str]] = {}
    for k, v in (filters or {}).items():
        try:
            dim = C.resolve_dimension(k)
        except C.ToolError:
            out[k] = v
            continue
        mapped = (
            _map_words(_as_list(v))
            if (dim == "Sub-CG" or (dim in PRD_INDUSTRY_FIELDS and not explicit))
            else None
        )
        if mapped is None:
            out[k] = v
        elif dim == "Sub-CG":
            out[k] = mapped if isinstance(v, list) or len(mapped) > 1 else mapped[0]
        else:
            remap[k] = mapped
    for k, mapped in remap.items():
        sub = next((kk for kk in out if _is_sub_cg(kk)), None)
        if sub is None:
            out["Sub-CG"] = mapped if len(mapped) > 1 else mapped[0]
        elif {fold(x) for x in _as_list(out[sub])} != {fold(x) for x in mapped}:
            out[k] = filters[k]  # conflicting Sub-CG: keep what the planner wrote
    return out


def _is_sub_cg(key: str) -> bool:
    try:
        return C.resolve_dimension(key) == "Sub-CG"
    except C.ToolError:
        return False


# ---------------------------------------------------------------- the perimeter statement
def _is_client(key: str) -> bool:
    try:
        return C.resolve_dimension(key) == load_semantic_layer().entities["master_client_l1"]["column"]
    except C.ToolError:
        return False


def _filter_text(filters: Filters, block: str | None = None, excludes_small: bool = False) -> str:
    """«Sub-CG = LS»; a client filter names its slice exactly (review g14): «Cliente X en todos los Sub-CG»
    (the whole Master Client, incl. its small-accounts slice) vs «Top Client › X» (the Sub-CG Top Client perimeter)."""
    parts, client = [], None
    sub_vals: list[str] | None = None
    for dim, v in filters.items():
        if excludes_small and _is_sub_cg(dim):
            continue  # every Sub-CG but «0»: said once as «sin pequeñas cuentas»
        vals = [C.label_display(x) for x in _as_list(v)]
        if _is_client(dim):
            client = ", ".join(vals)
            continue
        if block and B.SUB_IND.casefold() == _canon(dim).casefold():
            parts.append(
                B.block_text(block, [str(x) for x in _as_list(v)])
            )  # «Responsable NS (Sub-Ind: LS, Grifols)»
            continue
        if _is_sub_cg(dim):
            sub_vals = vals
        parts.append(f"{dim} = {', '.join(vals)}")
    if client is not None:
        if sub_vals is None:
            parts.append(f"Cliente {client} en todos los Sub-CG")
        elif len(sub_vals) == 1:
            parts = [p for p in parts if not p.startswith("Sub-CG = ")]
            parts.append(f"{sub_vals[0]} › {client}")
        else:
            parts.append(f"Cliente {client}")
    if excludes_small:
        parts.append("sin pequeñas cuentas (Sub-CG ≠ 0)")
    return " · ".join(parts)


def _canon(dim: str) -> str:
    try:
        return C.resolve_dimension(dim)
    except C.ToolError:
        return dim


def perimeter_text(plan: Plan, period_label: str) -> str | None:
    """«Sub-CG = LS · Sep FY27 (mes)»; None for intents that do not answer for a perimeter."""
    if plan.intent not in DATA_INTENTS and plan.intent not in ("alertas", "calidad", "acciones"):
        return None
    scope = _filter_text(plan.perimeter.filters, plan.perimeter.block, plan.perimeter.excludes_small)
    if plan.versus:  # «NS frente a JMP»: both perimeters, each as its own statement
        scope = (" frente a " if len(plan.versus) <= 2 else " · ").join(
            _filter_text(v.filters, v.block) or "todo el cierre" for v in plan.versus
        )
    if plan.intent == "alertas" and plan.perimeter.lens:
        scope = f"lente {plan.perimeter.lens}" + (f" · {scope}" if scope else "")
    return f"{scope or 'todo el cierre (sin filtros)'} · {period_label} (mes)"


def perimeter_footer(plan: Plan, period_label: str) -> str:
    text = perimeter_text(plan, period_label)
    return f"\n\n*Perímetro: {text}*" if text else ""


def stamp_subtitles(components: list[dict[str, Any]], plan: Plan, period_label: str) -> None:
    text = perimeter_text(plan, period_label)
    if text:
        for c in components:
            c["subtitle"] = text


# ---------------------------------------------------------------- planner timeout: friendly message
_SPLIT = re.compile(
    r"\?\s*¿?|;\s*|\s+además\s+|,?\s+y\s+(?=(?:qué|que|cuál|cual|cuánto|cuanto|cómo|como|dónde|donde|quién|"
    r"quien|explica|dime|compara|dame|por qué)\b)",
    re.I,
)


def split_suggestions(question: str) -> list[str]:
    parts = [p.strip(" ¿?,.;") for p in _SPLIT.split(question.strip())]
    parts = [p for p in parts if len(p) >= 8]
    return [f"¿{p[0].upper()}{p[1:]}?" for p in parts] if len(parts) >= 2 else []


def complex_question_message(question: str) -> str:
    parts = split_suggestions(question)
    if parts:
        listing = " ".join(f"{i}) {p}" for i, p in enumerate(parts[:4], 1))
        return f"La pregunta es compleja y no he podido planificarla a tiempo; prueba a dividirla: {listing}"
    return (
        "La pregunta es compleja y no he podido planificarla a tiempo; prueba a dividirla: primero la cifra "
        "(«¿Cuánto Revenue tiene Life Sciences?») y después la causa («¿Qué explica la desviación de Revenue "
        "vs plan en Life Sciences?»)."
    )


# ---------------------------------------------------------------- provenance of the perimeter (bank baseline P3)
# A filter may only come from the question, the previous plan (a follow-up carries its perimeter) or the product
# defaults (a Responsable block = its Sub-Ind set). Two words are ambiguous across hierarchies and were invented:
#   «top 3 cleintes»      -> Sub-CG «Top Client»   (only the English proper noun «Top Client(s)» names the Sub-CG)
#   «Transportation»      -> MM-Cluster + Segment MM-PRD  (a Cluster label unless Mid Market / MM is said)
MM_WORDS = re.compile(
    r"\bmm\b|mid[\s-]*market|\bmm-?prd\b|\bmm-?clusters?\b|mercado\s+medio|medianas?\s+empresas", re.I
)
TOP_CLIENT_WORDS = re.compile(
    r"\btop[\s-]*clients?\b", re.I
)  # «clientes» (Spanish) does NOT match: «top 3 clientes»
MM_SEGMENT = "MM-PRD"
CLIENT_DIM = "Master Client Level 1 Name"


def _dim_of(key: str) -> str | None:
    try:
        return C.resolve_dimension(key)
    except C.ToolError:
        return None


def _vals(v: Any) -> list[str]:
    return _as_list(v)


def carries(carried: Filters | None, dim: str, value: str) -> bool:
    """True when the previous plan's perimeter already holds this (dimension, value)."""
    for k, v in (carried or {}).items():
        if _dim_of(k) == dim and fold(value) in {fold(x) for x in _vals(v)}:
            return True
    return False


_PLAIN_CLUSTER = re.compile(
    r"\b(?:el\s+|del\s+|de\s+)?cluster\s+(?!por\b|de\b|en\b|y\b|con\b)[A-Za-zÁÉÍÓÚÑ]", re.I
)


def mm_context(question: str, carried: Filters | None) -> bool:
    """Mid Market is named in the question or already in the conversation's perimeter. «¿y el cluster Transportation?» after
    a MM-cluster answer NAMES the plain Cluster (the contrast the user is after: 13,05 % vs 11,97 %, qset M30.T1): the
    carried Mid Market perimeter does not override a cluster named in words."""
    if MM_WORDS.search(question or ""):
        return True
    if _PLAIN_CLUSTER.search(question or ""):
        return False
    return any(
        (_dim_of(k) == "Segment" and fold(MM_SEGMENT) in {fold(x) for x in _vals(v)})
        or _dim_of(k) == "MM-Cluster"
        for k, v in (carried or {}).items()
    )


def _labels(data: Any, dim: str) -> set[str]:
    fn = getattr(data, "dimension_values", None)
    if fn is None:
        return set()
    try:
        return {fold(x) for x in fn(dim)}
    except Exception:  # noqa: BLE001  (a missing column must never break a plan)
        return set()


def repair_perimeter(filters: Filters, question: str, carried: Filters | None, data: Any = None) -> Filters:
    """Drops / re-points the perimeter the planner INVENTED: Sub-CG «Top Client» without «Top Client(s)» in the question
    (the word «top» of «top 3 clientes»), Segment MM-PRD without Mid Market / MM, and an MM-Cluster label that also
    exists as a Cluster when the question does not say Mid Market (prefer Cluster; the label decides when it exists
    in only one of them, K-059)."""
    out: Filters = repoint_edge_columns(dict(filters or {}), question, carried)
    for k in list(out):
        if _dim_of(k) == "Sub-CG":
            vals = [
                v
                for v in _vals(out[k])
                if fold(v) != "top client"
                or TOP_CLIENT_WORDS.search(question or "")
                or carries(carried, "Sub-CG", v)
            ]
            if not vals:
                del out[k]
            elif len(vals) != len(_vals(out[k])):
                out[k] = vals if isinstance(out[k], list) else vals[0]
    if mm_context(question, carried):
        # Mid Market is said: a Cluster label that is also a Mid Market cluster is the MM-Cluster node (K-059; golden Q6:
        # `Cluster = Transportation` gave 521,34 k$ / 3,27 % instead of the Mid Market node 511,10 k$ / 2,16 %)
        mm_labels = _labels(data, "MM-Cluster")
        cl = next((k for k in out if _dim_of(k) == "Cluster"), None)
        if cl is not None and mm_labels and all(fold(x) in mm_labels for x in _vals(out[cl])):
            out["MM-Cluster"] = out.pop(cl)
            if not any(_dim_of(k) == "Segment" for k in out):
                out["Segment"] = MM_SEGMENT
        return out
    mmc = next((k for k in out if _dim_of(k) == "MM-Cluster"), None)
    seg = next(
        (k for k in out if _dim_of(k) == "Segment" and fold(MM_SEGMENT) in {fold(x) for x in _vals(out[k])}),
        None,
    )
    if mmc is not None:
        label = _vals(out[mmc])
        in_cluster = (
            all(fold(x) in _labels(data, "Cluster") for x in label) if _labels(data, "Cluster") else False
        )
        only_mm = all(fold(x) in _labels(data, "MM-Cluster") for x in label) and not in_cluster
        if only_mm:
            if seg is None:
                out["Segment"] = MM_SEGMENT  # the label exists only in the Mid Market hierarchy (K-059)
        else:
            out["Cluster"] = out.pop(mmc)
            if seg is not None:
                del out[seg]
    elif seg is not None:
        del out[seg]  # Mid Market was never asked for
    return out


def repoint_misplaced_clients(filters: Filters, data: Any = None) -> Filters:
    """«Missing Rev de Puig» planned as Sub-CG = «Puig»: a value that is no label of the dimension it was put in but
    resolves to a client of the close (alias or close match) is that client (Master Client Level 1 Name). The
    planner kept guessing the dimension (qset S159, flaky); the entity is not the planner's to place."""
    canonical = getattr(data, "canonical_filters", None)
    if canonical is None:
        return filters
    out: Filters = {}
    moved: list[str] = []
    for k, v in (filters or {}).items():
        dim = _dim_of(k)
        if dim is None or dim == CLIENT_DIM:
            out[k] = v
            continue
        keep, bad = [], []
        for x in _vals(v):
            try:
                canonical(
                    {k: x}
                )  # a real label of its dimension (also «0» / «Pequeñas cuentas») stays where it is
                keep.append(x)
            except Exception:  # noqa: BLE001
                bad.append(x)
        resolved: list[str] = []
        for x in bad:
            try:
                got = canonical({CLIENT_DIM: x}).get(CLIENT_DIM)
            except Exception:  # noqa: BLE001  (unknown name: the plan error stays the planner's repair message)
                got = None
            if got is None:
                keep.append(x)
            else:
                resolved.append(got if isinstance(got, str) else got[0])
        moved += resolved
        if keep:
            out[k] = keep if isinstance(v, list) else keep[0]
    if moved:
        prev = [x for x in _vals(out.get(CLIENT_DIM, []))]
        merged = list(dict.fromkeys([*prev, *moved]))
        out[CLIENT_DIM] = merged if len(merged) > 1 else merged[0]
    return out


def adapt_group_by(
    group_by: list[str], filters: Filters, question: str, carried: Filters | None
) -> list[str]:
    """«por cluster» inside Mid Market is MM-Cluster; MM-Cluster outside Mid Market is Cluster."""
    in_mm = any(
        _dim_of(k) == "Segment" and fold(MM_SEGMENT) in {fold(x) for x in _vals(v)}
        for k, v in filters.items()
    )
    out = []
    for d in group_by:
        if d == "Cluster" and in_mm:
            out.append("MM-Cluster")
        elif d == "MM-Cluster" and not (in_mm or mm_context(question, carried)):
            out.append("Cluster")
        else:
            out.append(d)
    return out


_SMALL_WORDS = re.compile(r"peque[ñn]as?\s+cuentas|sin\s+cliente|small\s+accounts?|sub-?cg\s*0\b|\b0\b", re.I)


DESIGNATION_DIMS = ("Client Designation H1 Official (Acc Edge/Edge Gov)", "Client Designation SepFY27 Review")
SEGMENT_CLASS = "Segment Classification-NEW"
_DESIGNATION_WORDS = re.compile(
    r"designaci|designation|\bh1\b|edge\s+gov|governed|official|review|\btbc\b|initial\s+list", re.I
)


def repoint_edge_columns(filters: Filters, question: str, carried: Filters | None) -> Filters:
    """«Accenture Edge» / «ELE» are values of THREE columns (Segment Classification-NEW and the two Client Designation ones) and
    differ (Mid Market Edge Revenue 10.228,60 vs 8.881,17 k$, bank MM-17): without the word «designación / H1 / Edge Governed»
    the segment classification is the reading (planner prompt rule 9)."""
    out: Filters = {}
    for k, v in (filters or {}).items():
        if (
            _dim_of(k) in DESIGNATION_DIMS
            and not _DESIGNATION_WORDS.search(question or "")
            and not any(carries(carried, d, x) for d in DESIGNATION_DIMS for x in _vals(v))
            and all(fold(x) in ("accenture edge", "ele") for x in _vals(v))
        ):
            out.setdefault(SEGMENT_CLASS, v)
            continue
        out[k] = v
    return out


def filter_supported(
    dim: str,
    value: str,
    question: str,
    plan_filters: Filters,
    block: str | None,
    carried: Filters | None,
    data: Any = None,
    prev_groups: Sequence[str] = (),
) -> bool:
    """(i) Is (dim = value) traceable to the question, the previous plan or the product defaults? A follow-up
    («¿y el peor cliente de ese Sub-CG?», «¿por qué?») may take a GROUP of the previous answer as its perimeter: the
    value of a dimension the previous plan listed (`prev_groups`)."""
    if carries(carried, dim, value) or dim in prev_groups:
        return True
    if block and dim == B.SUB_IND:
        return True
    q = fold(question)
    qa = _strip(q)
    f = fold(value)
    if dim == "Master Client Level 1 Name" or dim == "Country/ Location":
        from app.agents.consulta.v2 import entities as E  # lazy: entities reads this module

        if dim == "Country/ Location" and E.excluded(question, data)[0]:
            return not any(
                fold(x) == f for x in E.excluded(question, data)[0]
            )  # «sin Portugal»: every other country
        if dim == "Master Client Level 1 Name" and f in {fold(c) for c in E.named_clients(question, data)}:
            return True  # the engine's own resolver: «Sanofy» is SANOFI (curated alias, simplified name, near match)
    if dim == "Sub-CG" and f == "top client":
        return bool(TOP_CLIENT_WORDS.search(question))
    if dim == "Segment" and f == fold(MM_SEGMENT):
        clusters = _labels(
            data, "Cluster"
        )  # a label that is also a Cluster does NOT make the question Mid Market
        return mm_context(question, None) or any(
            _dim_of(k) == "MM-Cluster" and all(fold(x) in qa and fold(x) not in clusters for x in _vals(v))
            for k, v in plan_filters.items()
        )
    if value in ("0", "Pequeñas cuentas (sin cliente)") or f == "0":
        return bool(_SMALL_WORDS.search(q))
    if dim == "Sub-CG":
        words = load_semantic_layer().industry_word_map()
        for w, hit in words.items():
            hits = hit if isinstance(hit, list) else [hit]
            if f not in {fold(h) for h in hits}:
                continue
            if re.search(rf"(?<![\w/]){re.escape(w)}(?![\w/])", q):
                return True
            if any(
                len(t) >= 5 and re.search(rf"(?<![a-z0-9]){re.escape(t)}(?![a-z0-9])", qa)
                for t in re.findall(r"[a-z0-9]+", _strip(w))
            ):
                return True  # «Defense» is a word of «aerospace & defense» = Sub-CG A&D
    if dim in DESIGNATION_DIMS and f in ("accenture edge", "ele") and not _DESIGNATION_WORDS.search(q):
        return False  # the same value exists in the segment classification: the designation columns need their own word (MM-17)
    if dim == "Master Client Level 1 Name" and client_named(value, question):
        return True  # an alias of the close («ECI») or a typo of the name («Ferovial») is the client named
    fv = fold(_strip(value))
    if (len(fv) > 3 and fv in qa) or (
        len(fv) <= 3 and re.search(rf"(?<![a-z0-9]){re.escape(fv)}(?![a-z0-9])", qa)
    ):
        return True
    toks = [t for t in re.findall(r"[a-z0-9&]+", _strip(f)) if len(t) > 1 and t not in _GENERIC_TOKENS]
    return bool(toks) and any(re.search(rf"(?<![a-z0-9]){re.escape(t)}", qa) for t in toks)


def client_named(value: str, question: str) -> bool:
    """The question names this client by a curated alias («ECI» = CORTE INGLES) or by a typo of its name («Ferovial»:
    a word of >= 5 letters within a small edit distance of a token of the simplified name, qset S208 / S317)."""
    import difflib

    from app.agents.consulta.semantic import simplify_name

    q = fold(question)
    qa = _strip(q)
    for alias, target in load_semantic_layer().entities["master_client_l1"]["aliases"].items():
        if fold(target) == fold(value) and re.search(
            rf"(?<![a-z0-9]){re.escape(_strip(fold(alias)))}(?![a-z0-9])", qa
        ):
            return True
    words = [w for w in re.findall(r"[a-z0-9&]+", qa) if len(w) >= 5]
    toks = [t for t in simplify_name(value).split() if len(t) >= 5]
    return any(difflib.SequenceMatcher(None, w, t).ratio() >= CLIENT_TYPO_RATIO for w in words for t in toks)


CLIENT_TYPO_RATIO = 0.85
_GENERIC_TOKENS = {"grupo", "group", "holding", "holdings", "international", "sa", "sl", "slu", "sau", "ltd", "limited", "corp",
                   "corporation", "inc", "plc", "gmbh", "bv", "nv", "the", "de", "del", "la", "el", "los", "las", "ptf", "and",
                   "ag", "co", "spa"}  # fmt: skip


def _strip(s: str) -> str:
    import unicodedata

    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def unsupported_filters(
    plan: Plan, question: str, carried: Filters | None, data: Any = None, prev_groups: Sequence[str] = ()
) -> list[str]:
    """«Sub-CG = Top Client», «Segment = MM-PRD»…: the plan's filters that neither the question nor the previous plan
    nor a product default explains."""
    out: list[str] = []
    for k, v in plan.perimeter.filters.items():
        dim = _dim_of(k)
        if dim is None or (dim == "Sub-CG" and plan.perimeter.excludes_small):
            continue
        for val in _vals(v):
            if not filter_supported(
                dim, val, question, plan.perimeter.filters, plan.perimeter.block, carried, data, prev_groups
            ):
                out.append(f"{dim} = {C.label_display(val)}")
    return out
