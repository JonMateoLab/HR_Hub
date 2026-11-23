"""Conversational fidelity (design 20 RC-5): VC-10b, VC-15 and VC-16.

VC-10 only asks «were the slots the patch did NOT touch kept?». Two more things decide whether a follow-up turn is
a wrong answer shown as verified:

  VC-10b  a slot the patch DID touch stays coherent with the rest of the plan: a condition that turned into a test on
          the single aggregate (it filtered the rows, now there is one row), a grouping axis whose only group is the
          whole perimeter.
  VC-15   inherited context: the answer must be about what the conversation was about unless the user said otherwise.
          - a fresh query that drops the inherited perimeter is ANNOTATED when the question stands alone (D-2) and
            REJECTED when it refers back (`perimeter_widened`, raised by VC-10 with the same helper, so there is ONE
            implementation of «widened without a word»);
          - a patch that replaced the perimeter by the whole close with no word asking for it is rejected;
          - a «todo su bloque» / «en total» that left the perimeter as it was is rejected (it asked for a wider scope);
          - a back-reference («¿y su Sales?», «¿cuáles?») with nothing to refer to, answered over the whole close, is
            rejected.

  VC-16   a follow-up that NAMES a metric («¿y en Revenue?», «¿y el margen?», «¿y sus Sales?»): that metric must be in the
          answer, and what the previous answer had is kept unless the question changes it: the perimeter, the comparison
          base (plan / año pasado) and its form (abs / % / pp). A metric the catalog cannot compare against that base
          is shown without it and the answer SAYS so (annotated), never silently.

«Refers back» reuses the reader's cues (anaphora / ordinal / back mentions) and the short-follow-up phrases of
`state.patches` (connector, «de esos», «suma», «¿cuáles?», ordinals, the bare shapes); nothing here recognises a new
phrase except the rollup words, which no reader cue covers.

TRACE: docs/design/20-CONVERSATIONAL-LAYER.md §2.3 RC-5, D-2
"""

from __future__ import annotations

import re
from collections.abc import Iterable

from app.agents.consulta.v4.qpl import canonical
from app.agents.consulta.v4.qpl.patch import atom_family, perimeter_atoms
from app.agents.consulta.v4.qpl.schema import Axis, Cmp, PAll, Step
from app.agents.consulta.v4.qpl.validate import ENTITY_TYPES, walk
from app.agents.consulta.v4.state import patches as P
from app.agents.consulta.v4.state.model import shown_step
from app.agents.consulta.v4.verify.checks import (
    _DATA_OUTPUTS,
    PATCH_SLOTS,
    Finding,
    VerifyInput,
    _accepted_keys,
    _fail,
    _has_atoms,
)

_BACK_TYPES = frozenset({"anaphora", "ordinal", "back_cue"})
_CLITIC = ("los", "las", "lo", "la", "melos", "melas")
_CONNECTOR = re.compile(r"^(?:y|e|pero|ahora)\b")
# «¿Y todo su bloque?», «¿y en total?»: the user asks for the level ABOVE the one the conversation is on
_ROLLUP = re.compile(r"\b(?:en total|en conjunto|todo su|toda su|todos sus|todas sus|a nivel global|(?:para|sobre) el total(?!\s+(?:del?|de la)\s+(?!cierre|spp)))\b")
# the level above is the WHOLE close: «en total de SPP», «en todo SPP», «global», «todo el cierre»
_WHOLE_WORD = re.compile(r"\b(?:spp|global|globales|todo el cierre|todo el portfolio|el cierre entero)\b")
# a bare «en total» / «en conjunto» that names no level
_BARE_TOTAL = re.compile(r"^(?:y\s+)?(?:en\s+)?(?:total|conjunto)$")
# words by which the user widens on purpose («todo SPP», «los totales», «sin filtros», «todos los clusters»)
_WIDE_WORD = re.compile(
    r"\b(?:en total|en conjunto|todo|toda|todos|todas|total|totales|global|globales|cierre|spp|sin filtros?)\b"
)
_AGGREGATE_PATCH_SLOTS = frozenset({"condition", "group_by", "output"})


def _types(v: VerifyInput) -> set[str]:
    return {m.type for m in (v.ctx.mentions or {}).values() if not m.ignorable}


def _names_entity(v: VerifyInput) -> bool:
    return any(m.type in ENTITY_TYPES and not m.ignorable for m in (v.ctx.mentions or {}).values())


def refers_back(v: VerifyInput) -> bool:
    """The question leans on the previous answer: a reader back-cue, a connector («¿y…?»), the short-follow-up phrases of
    the patch recognisers, a possessive, or an ellipsis (short, with neither a measure nor a perimeter of its own)."""
    if not v.question:
        return False
    t = P.norm(v.question)
    if _types(v) & _BACK_TYPES:
        return True
    if _CONNECTOR.match(t) or P.RX_OF_THOSE.search(t):
        return True
    if any(rx.match(t) for rx in (P.RX_ARITH, P.RX_WHICH, P.RX_SUBJECT)):
        return True
    if P.RX_ORDER_THEM.match(t) and t.split()[0].endswith(
        _CLITIC
    ):  # «ordénalos», not «ordena los siete bloques»
        return True
    if P.is_bare_follow_up(v.question):
        return True
    # ellipsis: short and the reader found nothing of its own in it (no measure, perimeter, period, axis, cue…)
    return len(t.split()) <= P.MAX_TOKENS and _types(v) <= {"filler", "courtesy"}


def self_contained(v: VerifyInput) -> bool:
    """A question that stands on its own: it says what it measures and does not lean on the previous answer."""
    return bool(v.question) and "metric" in _types(v) and not refers_back(v)


def widened_without_a_word(v: VerifyInput) -> bool:
    """A NEW query (not a patch) in a conversation whose focus has a perimeter, with no perimeter at all and no word of
    the question that names one: the user never asked for a wider scope. (The single implementation: VC-10 rejects it
    when the question refers back, VC-15 annotates it when the question stands alone.)"""
    focus, mentions = v.ctx.focus, v.ctx.mentions
    if focus is None or mentions is None or v.patch is not None or not _has_atoms(focus):
        return False
    if any(ps.output not in _DATA_OUTPUTS for ps, _sr in v.shown_steps()):
        return False  # meta / definición / sin_fuente / aclarar do not displace the data focus (§6.2)
    if _has_atoms(v.plan) or any(
        type(n).__name__ in ("PMention", "SwapMention") for _p, n, _s in walk(v.plan)
    ):
        return False
    return not _names_entity(v)


# ---------------------------------------------------------------- VC-15
def _annotate(code: str, text: str) -> Finding:
    return Finding("VC-15", "annotate", code, text, caveat=text)


def _focus_was_a_breakdown(v: VerifyInput) -> bool:
    """The step in force listed or broke down rows (a ranking, a grouping, a composition) inside its perimeter."""
    fs = canonical(v.ctx.focus).steps[-1]  # type: ignore[arg-type]
    return bool(fs.group_by) or fs.output in ("ranking", "composicion", "conteo")


def _rollup_not_widened(v: VerifyInput) -> list[Finding]:
    """«¿Y todo su bloque?» / «¿y en total?» asked for a level above the perimeter. Two readings of «en total»:

    - after a breakdown or list INSIDE a narrowed perimeter, a bare «en total» / «en conjunto» is that perimeter's total
      (the answer is one figure, and says so: ACCEPTED with the scope made visible);
    - «en total de SPP», «en todo SPP», «global», «todo el cierre», «todo su bloque»… name the level above: the answer
      must be about it, so a perimeter that stayed the same is rejected.
    It is rejected whenever the answer is neither: an unchanged perimeter over a figure that was already one value (the
    narrow scope repeated under a wider name) or a bare «en total» that still lists rows."""
    focus, patch = v.ctx.focus, v.patch
    if focus is None or not v.question or not _has_atoms(focus):
        return []
    if patch is None and not refers_back(v):  # a fresh QUERY for «¿y para el total con X?» is read too (hold-out FU-BIND)
        return []
    t = P.norm(v.question)
    whole = _WHOLE_WORD.search(t) is not None
    if not whole and (_names_entity(v) or not _ROLLUP.search(t)):
        return []
    if not whole and patch is not None and any(op.op in ("focus", "set_perimeter") for op in patch.ops):
        return []
    fs, es = canonical(focus).steps[-1], canonical(v.plan).steps[-1]
    if fs.perimeter != es.perimeter:
        return []
    if not whole and _BARE_TOTAL.search(t) and _focus_was_a_breakdown(v) and not es.group_by:
        text = "«En total» es el total de este mismo perímetro, no el de todo el cierre."
        return [
            Finding("VC-15", "annotate", "rollup_of_the_perimeter", text, "steps[0].perimeter", caveat=text)
        ]
    return [
        _fail(
            "VC-15",
            "rollup_not_widened",
            "La pregunta pide el nivel superior y el perímetro de la respuesta es el mismo de la conversación.",
            "steps[0].perimeter",
        )
    ]


def _patch_widened(v: VerifyInput) -> list[Finding]:
    """A patch that swapped the perimeter for the whole close while no word of the question names or widens it
    («¿Y el mejor?» after a client: the best of ALL clients is another question)."""
    focus, patch = v.ctx.focus, v.patch
    if focus is None or patch is None or not v.question or not _has_atoms(focus):
        return []
    if not any(op.op == "set_perimeter" for op in patch.ops) or any(op.op == "focus" for op in patch.ops):
        return []
    if _has_atoms(v.plan) or _names_entity(v) or _WIDE_WORD.search(P.norm(v.question)):
        return []
    if any(ps.output not in _DATA_OUTPUTS for ps, _sr in v.shown_steps()):
        return []
    return [
        _fail(
            "VC-15",
            "perimeter_widened_by_patch",
            "El parche sustituyó el perímetro por todo el cierre y la pregunta no pide ampliarlo.",
            "steps[0].perimeter",
        )
    ]


def _unresolved_back_reference(v: VerifyInput) -> list[Finding]:
    """«¿Y su Sales?» when the conversation holds no data focus although it has earlier turns (the last one was a «sin
    fuente», an error, a question): `su` refers to something the state no longer has, and the whole close is not it.
    A first message has nothing to refer to and is the reader's / WP-A's business, not a wrong answer; an answer that
    declares its own assumption («Asumo el resumen del cierre», the policy default after «da igual») is not silent."""
    if (
        v.ctx.focus is not None
        or v.patch is not None
        or not v.question
        or v.ctx.mentions is None
        or v.prior_turns < 1
        or v.doc.assumptions
    ):
        return []
    if _has_atoms(v.plan) or _names_entity(v) or not refers_back(v):
        return []
    if any(ps.output not in _DATA_OUTPUTS for ps, _sr in v.shown_steps()):
        return []
    if any(type(n).__name__ in ("PMention", "SwapMention") for _p, n, _s in walk(v.plan)):
        return []
    return [
        _fail(
            "VC-15",
            "back_reference_unresolved",
            "La pregunta remite a una respuesta anterior que no tiene un foco y se respondió sobre todo el cierre.",
            "steps[0].perimeter",
        )
    ]


def _sum_not_over_shown(v: VerifyInput) -> list[Finding]:
    """«¿cuánto suman?» / «suma?» after a listing adds up the rows the user SAW. A plan that is not a patch focused on
    those rows answers another figure (production 2026-11-03: the perimeter's total after a 5-client list, verified)."""
    focus = v.ctx.focus
    if focus is None or not v.question or not P.RX_SUM.match(P.norm(v.question)):
        return []
    fs = canonical(focus).steps[-1]
    if not (fs.output == "ranking" or fs.group_by):
        return []  # rows were not shown (a count, a single figure): there is no list to add up
    if v.patch is not None and any(op.op == "focus" for op in v.patch.ops):
        return []
    return [
        _fail(
            "VC-15",
            "sum_not_over_shown_rows",
            "La pregunta suma las filas mostradas y el plan responde otra cifra (no se limita a esas filas).",
            "steps[0].perimeter",
        )
    ]


def vc15(v: VerifyInput) -> list[Finding]:
    out: list[Finding] = []
    if widened_without_a_word(v) and self_contained(v):
        out.append(
            _annotate(
                "inherited_perimeter_dropped",
                "La pregunta no nombra ningún perímetro, así que la respuesta es sobre todo el cierre y no sobre el "
                "de la pregunta anterior.",
            )
        )
    out += _patch_widened(v) + _rollup_not_widened(v) + _unresolved_back_reference(v) + _sum_not_over_shown(v)
    return out


# ---------------------------------------------------------------- VC-10b
def _touched(v: VerifyInput) -> set[str]:
    return {s for op in (v.patch.ops if v.patch else ()) for s in PATCH_SLOTS.get(op.op, ())}


def _condition_on_aggregate(v: VerifyInput) -> list[Finding]:
    """A condition filters ROWS. After a patch turned the list into one value (`valor`, no grouping) or added the
    condition to one, it tests the single aggregate: «¿cuánto suman los negativos?» answered with the total of the
    perimeter, negatives and positives together."""
    if not _touched(v) & _AGGREGATE_PATCH_SLOTS:
        return []
    out: list[Finding] = []
    for ps, _sr in v.shown_steps():
        if ps.condition is not None and ps.output == "valor" and not ps.group_by and ps.population is None:
            out.append(
                _fail(
                    "VC-10",
                    "condition_on_aggregate",
                    "La condición filtraba filas y el paso ya es un solo valor: se evalúa sobre el total.",
                    f"steps[{ps.id}].condition",
                )
            )
    return out


def _condition_measure_not_shown(v: VerifyInput) -> list[Finding]:
    """A condition the patch added on a measure the answer does not show: the reader cannot see why the rows are there."""
    if "condition" not in _touched(v):
        return []
    out: list[Finding] = []
    for ps, _sr in v.shown_steps():
        if ps.condition is None or ps.output not in ("ranking", "valor") or not ps.measures:
            continue
        for _p, n, _s in walk(ps.condition):
            if isinstance(n, Cmp) and not any(
                n.measure.key in _accepted_keys(v.catalog, m) or m.key == n.measure.key for m in ps.measures
            ):
                out.append(
                    _fail(
                        "VC-10",
                        "condition_measure_not_shown",
                        f"La condición es sobre {n.measure.key} y esa medida no está en la respuesta.",
                        f"steps[{ps.id}].condition",
                    )
                )
    return out


def _degenerate_group(v: VerifyInput) -> list[Finding]:
    """A patch grouped by an axis of ANOTHER family than the perimeter and the one group it returned is the perimeter
    itself (a ranking of «1 bloque» that is one Sub-CG). The answer is true, but it reads as a comparison it is not:
    annotated, never rejected (a rejection would hide the cases where that single row is the point)."""
    if "group_by" not in _touched(v):
        return []
    res = v.steps
    out: list[Finding] = []
    for ps, _sr in v.shown_steps():
        axes = [a for a in ps.group_by if isinstance(a, Axis)]
        if ps.output != "ranking" or not axes or getattr(res.get(ps.id), "rows_total", 0) != 1:
            continue
        fams = {atom_family(a) for a in perimeter_atoms(ps.perimeter) if not isinstance(a, PAll)} - {None}
        fam = {f"{'set' if a.kind == 'set' else 'filter'}:{a.name}" for a in axes}
        if fams and not fam & fams:
            text = "Con este perímetro el eje pedido solo tiene un grupo: el resultado es el del propio perímetro."
            out.append(
                Finding(
                    "VC-10",
                    "annotate",
                    "group_axis_degenerate",
                    text,
                    f"steps[{ps.id}].group_by",
                    caveat=text,
                )
            )
    return out


def vc10b(v: VerifyInput) -> list[Finding]:
    if v.patch is None:
        return []
    return _condition_on_aggregate(v) + _condition_measure_not_shown(v) + _degenerate_group(v)


__all__: Iterable[str] = ("refers_back", "self_contained", "vc10b", "vc15", "widened_without_a_word")


# ---------------------------------------------------------------- VC-16
_BASE_WORDS = {"plan": "el plan", "lfy": "el año pasado"}
_PERIMETER_MENTIONS = frozenset({"client", "dim_value", "block", "set", "lens"})
_CHANGES_COMPARISON = frozenset({"vs_cue", "form_cue"})
# ops by which the patch itself says «another comparison» / «another perimeter»: the user's explicit change
_VS_OPS = frozenset(
    {"set_vs", "set_measures", "add_measure"}
)  # a patch that re-declares the measures chose their comparison
_PERIMETER_OPS = frozenset({"set_perimeter", "narrow", "swap", "focus", "exclude", "compare_with"})


def _note(code: str, text: str) -> Finding:
    return Finding("VC-16", "annotate", code, text, "steps[0].measures", caveat=text)


def _named_metric(v: VerifyInput) -> str | None:
    """The ONE measure the question names (a metric mention the reader bound to a catalog measure), else None."""
    keys = {
        m.value
        for m in (v.ctx.mentions or {}).values()
        if m.type == "metric" and not m.ignorable and m.value and not m.value.startswith("unknown:")
    }
    return next(iter(keys)) if len(keys) == 1 else None


def _vc16_applies(v: VerifyInput) -> bool:
    return (
        v.ctx.focus is not None
        and v.prior_turns >= 1
        and bool(v.question)
        and (v.patch is None or v.patch.pop == 0)
        and refers_back(v)
    )


def _comparisons(step: Step, key: str | None) -> list[tuple[str, str]]:
    """(base, form) of every comparison the step's measures of `key` carry, in order, without repeats."""
    seen: list[tuple[str, str]] = []
    for m in step.measures:
        if m.key == key and m.vs is not None and (m.vs.base, m.vs.form) not in seen:
            seen.append((m.vs.base, m.vs.form))
    return seen


def _kept_comparison(v: VerifyInput, key: str, fs: Step, ps: Step) -> list[Finding]:
    prim = P._primary(fs)
    before = _comparisons(fs, prim.key if prim else None)
    if not before:
        return []
    if _types(v) & _CHANGES_COMPARISON or any(op.op in _VS_OPS for op in (v.patch.ops if v.patch else ())):
        return []  # the question names another base or form: that is the user's change
    now = _comparisons(ps, key)
    cat = v.catalog
    path = f"steps[{ps.id}].measures"
    bases = list(dict.fromkeys(b for b, _f in before))
    ok_before = [(b, f) for b, f in before if cat.comparison_target(key, b, f)]
    if not now:
        if any(
            cat.comparison_target(key, b, f) for b in bases for f in cat.kind_forms(cat.measure_kind(key))
        ):
            return [
                _fail(
                    "VC-16",
                    "follow_up_vs_dropped",
                    f"La respuesta anterior comparaba con «{bases[0]}» y esta ya no.",
                    path,
                )
            ]
        label = _BASE_WORDS.get(bases[0], bases[0])
        return [
            _note(
                "follow_up_vs_unavailable",
                f"«{key}» no se compara con {label}, así que la muestro sin esa comparación.",
            )
        ]
    if not {b for b, _f in now} & set(bases):
        return [
            _fail(
                "VC-16",
                "follow_up_vs_changed",
                f"La base de comparación pasó de «{bases[0]}» a «{now[0][0]}».",
                path,
            )
        ]
    if any(bf not in now for bf in ok_before):
        return [
            _fail(
                "VC-16",
                "follow_up_form_dropped",
                "La forma de la comparación de la respuesta anterior se perdió.",
                path,
            )
        ]
    return []


def _kept_perimeter(v: VerifyInput, fs: Step, ps: Step) -> list[Finding]:
    """Every atom the previous answer's perimeter had is still in this one, unless a word of the question changes it."""
    if (
        _types(v) & _PERIMETER_MENTIONS
        or fs.sides is not None
        or ps.sides is not None
        or _WIDE_WORD.search(P.norm(v.question))
        or any(op.op in _PERIMETER_OPS for op in (v.patch.ops if v.patch else ()))
    ):
        return []
    before = [a.model_dump() for a in perimeter_atoms(fs.perimeter) if not isinstance(a, PAll)]
    if not before:
        return []
    now = [a.model_dump() for a in perimeter_atoms(ps.perimeter)]
    if all(a in now for a in before) or all(isinstance(a, PAll) for a in perimeter_atoms(ps.perimeter)):
        return []  # a whole-close answer is VC-15's (`perimeter_widened` / `inherited_perimeter_dropped`)
    return [
        _fail(
            "VC-16",
            "follow_up_perimeter_dropped",
            "La respuesta soltó parte del perímetro de la pregunta anterior sin que la pregunta lo pidiera.",
            f"steps[{ps.id}].perimeter",
        )
    ]


def _sibling_swap(v: VerifyInput) -> bool:
    """«¿y CGS?»: a short follow-up that names only a perimeter (no metric, axis, cue or period): the measure and its
    comparison must stay the previous answer's, only the member changes."""
    types = _types(v)
    return bool(types & _PERIMETER_MENTIONS) and types <= (_PERIMETER_MENTIONS | {"filler", "courtesy"})


def _sibling(v: VerifyInput) -> list[Finding]:
    fs = shown_step(canonical(v.ctx.focus))  # type: ignore[arg-type]
    prim = P._primary(fs)
    if prim is None or fs.sides is not None or fs.output not in _DATA_OUTPUTS:
        return []
    out: list[Finding] = []
    for ps, _sr in v.shown_steps():
        if ps.output not in _DATA_OUTPUTS or not ps.measures:
            continue
        if not any(m.key == prim.key for m in ps.measures):
            out.append(
                _fail(
                    "VC-16",
                    "follow_up_measure_dropped",
                    f"La respuesta ya no lleva «{prim.key}».",
                    f"steps[{ps.id}].measures",
                )
            )
            continue
        out += _kept_comparison(v, prim.key, fs, ps)
    return out


_POSSESSIVE = re.compile(r"^(?:y\s+)?(?:su|sus|ese|esa|este|esta|el\s+mismo|la\s+misma)\b|\b(?:su|sus)\s+\w+")


def _subject_lost(v: VerifyInput) -> list[Finding]:
    """«¿y su CCI% vs plan?» after ONE row (a singular superlative: «el mm-cluster más grande»): «su» is that row. An answer that
    lists several rows of the same axis lost the subject (hold-out FU-BIND: the five clusters in the place of the one asked)."""
    fs = shown_step(canonical(v.ctx.focus))  # type: ignore[arg-type]
    if (
        fs.output != "ranking"
        or fs.limit != 1
        or len(fs.group_by) != 1
        or fs.sides is not None
        or not _POSSESSIVE.search(P.norm(v.question))
        or re.search(r"\b(?:los|las|todos|todas|cada|sus\s+\d+|sus\s+(?:dos|tres|cuatro|cinco))\b", P.norm(v.question))
    ):
        return []
    out: list[Finding] = []
    for ps, _sr in v.shown_steps():
        if ps.output == "ranking" and ps.group_by == fs.group_by and ps.limit != 1 and ps.sides is None:
            out.append(
                _fail(
                    "VC-16",
                    "follow_up_subject_lost",
                    "Tu pregunta se refería a la fila que encabezaba la respuesta anterior y esta lista varias.",
                    f"steps[{ps.id}].limit",
                )
            )
    return out


def vc16(v: VerifyInput) -> list[Finding]:
    if not _vc16_applies(v):
        return []
    lost = _subject_lost(v)
    if lost:
        return lost
    key = _named_metric(v)
    if key is None:
        return _sibling(v) if _sibling_swap(v) else []
    if any(isinstance(st.condition, Cmp) and st.condition.measure.key == key for st in v.plan.steps):
        return []  # the metric the question names is the one a threshold is read in («clientes de menos de 100 k$ de revenue»)
    fs = shown_step(canonical(v.ctx.focus))  # type: ignore[arg-type]
    out: list[Finding] = []
    for ps, _sr in v.shown_steps():
        if ps.output not in _DATA_OUTPUTS or not ps.measures:
            continue
        if not any(  # the k€ basis of last year (trait 7) is how «Revenue contra el año pasado, en k€» shows Revenue
            m.key == key or key in _accepted_keys(v.catalog, m) or m.key in (f"{key} Restated", f"{key} Prior Year")
            for m in ps.measures
        ):
            out.append(
                _fail(
                    "VC-16",
                    "follow_up_metric_missing",
                    f"Preguntaste por «{key}» y la respuesta no la lleva.",
                    f"steps[{ps.id}].measures",
                )
            )
            continue
        out += _kept_comparison(v, key, fs, ps) + _kept_perimeter(v, fs, ps)
    return out
