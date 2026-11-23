"""QPL validation rules QV-01 … QV-30 (design §3.3).

`validate(plan, catalog, ctx) -> list[QVError]` applies the rules in order and stops at the first rule that fails
(all findings of that rule are returned); `[]` means valid. Each rule owns its error code; the code travels to the LLM
in the repair prompt and into the trace.

Evidence comes through two small interfaces, never globals:
- `Catalog` (catalog.py): what the plan may name.
- `ValidationContext`: what the resolver / state know about THIS turn (mention table, numbers, focus, shown results,
  guard signal). Rules that cross-check the plan against the mention table are skipped when the context carries no
  table (`mentions is None`); rules whose evidence is a proof (QV-22 sin_fuente, QV-24 refusal, QV-26 patch focus, QV-28
  small accounts) fail closed: no evidence, no permission.

QV-30 (canonical form idempotent) is a tested property (hypothesis), not a runtime check: see canonical.py.

TRACE: docs/design/18-CONSULTA-V3-DESIGN.md §3.3; K-058, K-059, K-060, ADR-0003, ADR-0028
"""

from __future__ import annotations

import itertools
import re
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, replace
from typing import Any

from pydantic import BaseModel, ValidationError

from app.agents.consulta.semantic import fold
from app.agents.consulta.v4.qpl.catalog import MONEY, Catalog
from app.agents.consulta.v4.qpl.schema import (
    Axis,
    ClarifySpec,
    Cmp,
    DefinitionSpec,
    Materiality,
    MeasureSpec,
    MetaSpec,
    NoSource,
    PAll,
    Patch,
    Perimeter,
    PFilter,
    PIntersect,
    Plan,
    PLens,
    PMention,
    PNot,
    PSet,
    PUnion,
    Query,
    Refusal,
    ReplaceMeasure,
    ResultRef,
    SetGroupBy,
    SetOrder,
    SetOutput,
    SetVs,
    Step,
    SwapMention,
    Threshold,
    parse_turn_plan,
)
from app.agents.consulta.v4.qpl.units import NumberInfo, UnitError, to_engine

_MENTION_RE = re.compile(r"^m\d{1,2}$")

ENTITY_TYPES = frozenset({"client", "dim_value", "set", "lens", "block", "industry", "entity"})
DEFINABLE_TYPES = frozenset({"glossary", "metric", "dimension"})
# Mention types the plan must consume (QV-05); anything else (courtesy, filler…) may stay unused.
CONSUMABLE_TYPES = ENTITY_TYPES | {
    "metric", "vs_plan", "vs_lfy", "form", "output", "ref", "severity", "axis", "population", "materiality_cue",
    "back_cue",
}  # fmt: skip
# `population: rows` (count Book1 rows of one row type, with and without an amount): compile / execute / conteo build it
# since WP-F; the flag stays so a build without them can switch the rule back on.
ROWS_POPULATION_BUILT = True
MAX_STEPS, MAX_MEASURES, MAX_TERMS, MAX_REQUESTS = 6, 6, 8, 24


# ---------------------------------------------------------------- public types
@dataclass(frozen=True)
class QVError:
    """`QplError{code, path, message_es, hint}` of §3.3."""

    code: str
    path: str
    message_es: str
    hint: str = ""


QplError = QVError


def triage_lines(errs: Iterable[QVError], limit: int = 4) -> list[str]:
    """What a trace keeps of the errors that sank a plan (hold-out S-5: only the codes were recorded, so QV-01 / QV-04 could
    not be classed afterwards): code, where, and the first words of the message. No plan text, no figures."""
    return [f"{e.code} {e.path}: {e.message_es[:140]}" for e in list(errs)[:limit]]


@dataclass(frozen=True)
class MentionInfo:
    """One row of the MentionTable, as far as validation needs it."""

    id: str
    type: str  # see ENTITY_TYPES / DEFINABLE_TYPES / CONSUMABLE_TYPES, plus refusal_cue, courtesy…
    value: str | None = (
        None  # what it resolves to: metric key, set/dim name, plan|lfy, output, axis name, term…
    )
    label: str = ""  # text as shown to the user (named refs match rows by it)
    family: str | None = None  # dimension family of an entity mention (QV-14)
    resolution: str = "exact"  # exact | alias | near | none
    ambiguity: str | None = None  # id of a catalog `ambiguities` entry
    ignorable: bool = False  # policy allows leaving it unused (courtesy, fillers)


@dataclass(frozen=True)
class ResultInfo:
    """A result already shown to the user (state.results), seen from this turn: turn=-1 is the previous one."""

    turn: int
    step: str
    n_rows: int
    row_labels: tuple[str, ...] = ()
    load_id: str | None = None


@dataclass(frozen=True)
class ValidationContext:
    level: str = "turn"  # turn (TurnPlan from the LLM / recognizer) | bound (BoundQuery, after bind.py)
    mentions: Mapping[str, MentionInfo] | None = None
    numbers: Mapping[str, NumberInfo] | None = None
    ignored: frozenset[str] = frozenset()  # mention ids the policy lets this turn leave unused
    guard_signal: str | None = None  # refusal policy raised by the guard (RF-*)
    provenance: frozenset[str] | None = (
        None  # allowed perimeter atoms: set:<n>[:<member>], lens:<l>, filter:<dim>=<v|*>
    )
    focus: Query | None = None
    focus_atom_types: frozenset[str] = frozenset()  # mention types of the focus perimeter's atoms (QV-26)
    results: tuple[ResultInfo, ...] | None = None
    load_id: str | None = None
    loaded_quarters: frozenset[str] | None = None  # None: the catalog's `time.loaded.quarter`
    clarify_allowed: frozenset[str] | None = None  # slots CL-1…CL-3 permit asking for
    mm_context: bool = False  # the axis came from a mention in Mid Market context (QV-10)
    default_limit: int = 5  # policy default of a ranking without `limit`
    unit_conflict: bool = False  # the resolver saw a unit the catalog cannot honour (sin_fuente(unit))
    rows_asked: bool = (
        False  # the question counts ROWS of Book1 («cuántas filas»): a count of groups is another answer
    )
    apply_patch: Callable[[Query, Patch], Query] | None = None  # patch.py, for QV-27
    unknown_entities: tuple[str, ...] = ()  # names the question gives that the close does not have (HN-4): no plan may drop them


# ---------------------------------------------------------------- traversal helpers
def walk(node: Any, path: str = "", step: Step | None = None) -> Iterator[tuple[str, Any, Step | None]]:
    """Every model node of the plan with its JSON-ish path and the enclosing step (None outside steps)."""
    if isinstance(node, BaseModel):
        if isinstance(node, Step):
            step = node
        yield path, node, step
        for name in type(node).model_fields:
            yield from walk(getattr(node, name), f"{path}.{name}" if path else name, step)
    elif isinstance(node, tuple):
        for i, x in enumerate(node):
            yield from walk(x, f"{path}[{i}]", step)


def _steps(plan: Plan) -> tuple[Step, ...]:
    return plan.steps if isinstance(plan, Query) else ()


def _err(code: str, path: str, msg: str, hint: str = "") -> QVError:
    return QVError(code, path, msg, hint)


def _consumed_by_perimeter(p: Perimeter) -> Iterator[Any]:
    yield p
    for a in getattr(p, "args", ()):
        yield from _consumed_by_perimeter(a)
    if isinstance(p, PNot):
        yield from _consumed_by_perimeter(p.arg)
        yield from _consumed_by_perimeter(p.within)


def _perimeter_names(p: Perimeter) -> set[str]:
    """Named sets / lenses a perimeter touches (for the `requires` checks)."""
    out: set[str] = set()
    for n in _consumed_by_perimeter(p):
        if isinstance(n, PSet):
            out.add(n.name)
        elif isinstance(n, PLens):
            out.add(f"lens:{n.lens}")
    return out


# ---------------------------------------------------------------- QV-02 catalog
def qv02(plan: Plan, cat: Catalog, ctx: ValidationContext) -> list[QVError]:
    errs: list[QVError] = []
    for path, n, _ in walk(plan):
        if isinstance(n, MeasureSpec):
            if not cat.has_measure(n.key):
                errs.append(_err("QV-02", f"{path}.key", f"La medida «{n.key}» no existe en el catálogo."))
            elif n.variant == "operations":
                target = cat.comparison_target(n.key, n.vs.base, n.vs.form) if n.vs else n.key
                if not target or not cat.operations_variant(target):
                    errs.append(
                        _err(
                            "QV-02",
                            f"{path}.variant",
                            "La variante «operations» solo existe para B/(W) Plan (ADR-0003).",
                        )
                    )
        elif isinstance(n, ReplaceMeasure) and n.old is not None and not cat.has_measure(n.old):
            errs.append(_err("QV-02", f"{path}.old", f"La medida «{n.old}» no existe en el catálogo."))
        elif isinstance(n, Axis):
            if n.kind == "dim" and cat.dimension(n.name) is None:
                errs.append(
                    _err("QV-02", f"{path}.name", f"La dimensión «{n.name}» no existe en el catálogo.")
                )
            elif n.kind == "set" and (cat.named_set(n.name) is None or not cat.named_set(n.name).groupable):
                errs.append(
                    _err("QV-02", f"{path}.name", f"«{n.name}» no es un conjunto agrupable del catálogo.")
                )
            elif n.kind == "measure_axis" and cat.measure_axis(n.name) is None:
                errs.append(
                    _err("QV-02", f"{path}.name", f"El eje de medida «{n.name}» no existe en el catálogo.")
                )
        elif isinstance(n, PSet):
            s = cat.named_set(n.name)
            if s is None:
                errs.append(
                    _err("QV-02", f"{path}.name", f"El conjunto «{n.name}» no existe en el catálogo.")
                )
            elif n.member is not None and n.member not in s.members:
                errs.append(_err("QV-02", f"{path}.member", f"«{n.member}» no es miembro de «{n.name}»."))
        elif isinstance(n, PLens) and not cat.has_lens(n.lens):
            errs.append(_err("QV-02", f"{path}.lens", f"La lente «{n.lens}» no existe en el catálogo."))
        elif isinstance(n, PFilter) and cat.dimension(n.dim) is None:
            errs.append(_err("QV-02", f"{path}.dim", f"La dimensión «{n.dim}» no existe en el catálogo."))
        elif isinstance(n, MetaSpec):
            if n.rule is not None and not cat.has_alert_rule(n.rule):
                errs.append(_err("QV-02", f"{path}.rule", f"La regla de alerta «{n.rule}» no existe."))
            if n.lens is not None and not cat.has_lens(n.lens):
                errs.append(_err("QV-02", f"{path}.lens", f"La lente «{n.lens}» no existe en el catálogo."))
        elif isinstance(n, NoSource) and n.topic is not None and not cat.has_no_source_topic(n.topic):
            errs.append(
                _err("QV-02", f"{path}.topic", f"El tema «{n.topic}» no está en el catálogo (no_source).")
            )
    return errs


# ---------------------------------------------------------------- QV-03 the LLM writes no labels or figures
def qv03(plan: Plan, cat: Catalog, ctx: ValidationContext) -> list[QVError]:
    errs: list[QVError] = []
    bound = ctx.level == "bound"
    for path, n, _ in walk(plan):
        if isinstance(n, PFilter) and not bound:
            errs.append(
                _err(
                    "QV-03",
                    path,
                    "Un TurnPlan no lleva PFilter: las etiquetas las pone el código.",
                    "usa una mención",
                )
            )
        elif isinstance(n, PMention) and bound:
            errs.append(_err("QV-03", path, "El plan ligado no puede llevar menciones sin ligar."))
        elif isinstance(n, Threshold):
            if bound:
                if n.value is None or n.unit is None or n.number is not None:
                    errs.append(
                        _err(
                            "QV-03",
                            path,
                            "Un umbral ligado lleva valor y unidad del motor, y ningún número sin ligar.",
                        )
                    )
            elif n.unit is not None or (n.value is not None and n.value != 0):
                errs.append(
                    _err(
                        "QV-03",
                        path,
                        "El LLM no escribe cifras: un número va como Threshold.number (solo se admite value 0).",
                    )
                )
            elif (n.number is None) == (n.value is None):
                errs.append(
                    _err(
                        "QV-03",
                        path,
                        "Un umbral lleva un número leído (number) o el valor 0, no ambos ni ninguno.",
                    )
                )
    return errs


# ---------------------------------------------------------------- QV-04 mention / number ids exist and fit their use
def _count_values(ctx: ValidationContext) -> set[float]:
    return {n.value for n in (ctx.numbers or {}).values() if n.role == "count"}


def qv04(plan: Plan, cat: Catalog, ctx: ValidationContext) -> list[QVError]:
    errs: list[QVError] = []
    ms, ns = ctx.mentions, ctx.numbers

    def need_entity(mid: str | None, path: str) -> None:
        if ms is None or mid is None:
            return
        m = ms.get(mid)
        if m is None:
            errs.append(_err("QV-04", path, f"La mención {mid} no existe en la tabla de menciones."))
        elif m.type not in ENTITY_TYPES:
            errs.append(
                _err("QV-04", path, f"La mención {mid} es de tipo «{m.type}» y aquí hace falta una entidad.")
            )

    for path, n, _ in walk(plan):
        if isinstance(n, PMention):
            need_entity(n.id, f"{path}.id")
        elif isinstance(n, ResultRef):
            need_entity(n.mention, f"{path}.mention")
        elif isinstance(n, SwapMention):
            need_entity(n.new, f"{path}.new")
        elif isinstance(n, Threshold) and n.number is not None and ns is not None:
            num = ns.get(n.number)
            if num is None:
                errs.append(
                    _err(
                        "QV-04", f"{path}.number", f"El número {n.number} no existe en la tabla de menciones."
                    )
                )
            elif num.role == "count":
                errs.append(
                    _err(
                        "QV-04",
                        f"{path}.number",
                        f"El número {n.number} es un recuento («los 3»), no un umbral.",
                    )
                )
        elif isinstance(n, DefinitionSpec) and ms is not None and _MENTION_RE.match(n.term):
            m = ms.get(n.term)
            if m is None:
                errs.append(
                    _err("QV-04", f"{path}.term", f"La mención {n.term} no existe en la tabla de menciones.")
                )
            elif m.type not in DEFINABLE_TYPES:
                errs.append(
                    _err(
                        "QV-04",
                        f"{path}.term",
                        f"La mención {n.term} es de tipo «{m.type}»: una definición pide glosario, métrica o dimensión.",
                    )
                )
        elif isinstance(n, (NoSource,)) and ms is not None and n.mention is not None and n.mention not in ms:
            errs.append(
                _err(
                    "QV-04", f"{path}.mention", f"La mención {n.mention} no existe en la tabla de menciones."
                )
            )
    if ms is not None:
        for path, n, _ in walk(plan):
            if isinstance(n, ClarifySpec) and n.mention is not None and n.mention not in ms:
                errs.append(
                    _err(
                        "QV-04",
                        f"{path}.mention",
                        f"La mención {n.mention} no existe en la tabla de menciones.",
                    )
                )
    # the only figure the LLM may copy: a `limit` that is exactly a count read by the resolver (the note under E02)
    if ns is not None:
        allowed = _count_values(ctx) | {float(ctx.default_limit)}
        for path, n, _ in walk(plan):
            lim = n.limit if isinstance(n, (Step, SetOrder)) else None
            if lim is not None and float(lim) not in allowed:
                errs.append(
                    _err(
                        "QV-04",
                        f"{path}.limit",
                        f"El límite {lim} no coincide con ningún recuento leído en la pregunta.",
                    )
                )
    return errs


# ---------------------------------------------------------------- QV-05 mention coverage
def _consumption(plan: Plan, cat: Catalog) -> dict[str, set[str]]:
    c: dict[str, set[str]] = {
        k: set() for k in ("ids", "metrics", "bases", "forms", "outputs", "axes", "severity", "refs", "sets")
    }
    for _, n, _s in walk(plan):
        if isinstance(n, PMention):
            c["ids"].add(n.id)
        elif isinstance(n, PSet):
            c["sets"].add(n.name)
        elif isinstance(n, PLens):
            c["sets"].add(n.lens)
        elif isinstance(
            n, PFilter
        ):  # a BOUND plan (VC-03): the entity a mention read as is in the filter's values
            c["sets"].update(v for v in n.values if v is not None)
        elif isinstance(n, SwapMention):
            c["ids"].add(n.new)
        elif isinstance(n, Materiality):
            # «sin Not Assigned» / «sin pequeñas cuentas» on a client ranking IS this flag (patch.py `_exclude`): the
            # plan that carries it has consumed the word that asked for it
            for flag, name in (
                (n.exclude_not_assigned, "not_assigned"),
                (n.exclude_small_accounts, "small_accounts"),
            ):
                if flag == "yes":
                    c["sets"].add(name)
        elif isinstance(n, ResultRef):
            c["refs"].add("x")
            if n.mention:
                c["ids"].add(n.mention)
        elif isinstance(n, MeasureSpec):
            c["metrics"].add(n.key)
            for suffix in (" Restated", " Prior Year", " B/(W) LFY"):  # the k€ basis of last year IS «<métrica> vs año pasado»
                if n.key.endswith(suffix):
                    c["metrics"].add(n.key[: -len(suffix)])
                    c["bases"].add("lfy")
            if n.vs:
                c["bases"].add(n.vs.base)
                c["forms"].add(n.vs.form)
            else:  # «Revenue B/(W) Plan» written as ONE key (any variant) says the metric AND its base
                for metric, base in cat.comparison_sources(n.key):
                    c["metrics"].add(metric)
                    c["bases"].add(base)
        elif isinstance(n, ReplaceMeasure) and n.old:
            c["metrics"].add(n.old)
        elif (
            isinstance(n, SetVs) and n.vs is not None
        ):  # «¿y vs año pasado?» / «en %»: the patch carries the vs
            c["bases"].add(n.vs.base)
            c["forms"].add(n.vs.form)
        elif isinstance(n, Axis):
            c["axes"].add(n.name)
        elif isinstance(n, Step):
            c["outputs"].add(n.output)
            if isinstance(n.population, Axis):
                c["axes"].add(n.population.name)
        elif isinstance(n, SetOutput):
            c["outputs"].add(n.output)
        elif isinstance(n, MetaSpec) and n.severity:
            c["severity"].add(n.severity)
        elif isinstance(n, DefinitionSpec):
            c["ids"].add(n.term)
        elif isinstance(n, ClarifySpec) and n.mention:
            c["ids"].add(n.mention)
        elif isinstance(n, NoSource) and n.mention:
            c["ids"].add(n.mention)
    return c


def _compares(plan: Plan) -> bool:
    """«compara» / «vs» is carried by a `comparar` step, by a measure with a base, or by a ranking / composition of
    groups (comparing the groups of an axis IS listing them side by side)."""
    for _, n, _st in walk(plan):
        if isinstance(n, MeasureSpec) and n.vs is not None:
            return True
        if isinstance(n, Step) and (n.output == "comparar" or (n.output in ("ranking", "composicion") and n.group_by)):
            return True
    return False


def qv05(plan: Plan, cat: Catalog, ctx: ValidationContext) -> list[QVError]:
    if ctx.mentions is None or isinstance(plan, Refusal):
        return []
    if isinstance(plan, Query) and all(s.output in ("aclarar", "sin_fuente") for s in plan.steps):
        return []  # asking or declining consumes nothing by definition
    c = _consumption(plan, cat)
    for _, n, _s in walk(plan):  # «Sales B/(W) Plan» IS «Sales vs plan»: bind spells it as key + vs, the mention stays consumed
        if isinstance(n, MeasureSpec) and n.vs is not None:
            if target := cat.comparison_target(n.key, n.vs.base, n.vs.form):
                c["metrics"].update({target, f"{target} Operations"})
    by_type = {
        "metric": ("metrics", None), "vs_plan": ("bases", "plan"), "vs_lfy": ("bases", "lfy"),
        "form": ("forms", None), "output": ("outputs", None), "severity": ("severity", None),
        "axis": ("axes", None), "population": ("axes", None),
    }  # fmt: skip
    errs: list[QVError] = []
    for m in ctx.mentions.values():
        if m.type not in CONSUMABLE_TYPES or m.ignorable or m.id in ctx.ignored:
            continue
        if m.id in c["ids"]:
            ok = True
        elif m.type in ENTITY_TYPES:
            ok = m.value is not None and (m.value in c["sets"] or (m.type == "set" and m.value in c["axes"]))  # «por cartera»: the set IS the axis
        elif m.type == "ref":
            ok = bool(c["refs"]) or m.id in c["ids"]
        elif (
            m.type == "back_cue"
        ):  # «volviendo a lo de antes» is consumed by the patch that goes back (pop >= 1)
            ok = isinstance(plan, Patch) and plan.pop >= 1
        elif m.type == "materiality_cue":
            ok = any(isinstance(n, Materiality) for _, n, _s in walk(plan))
        else:
            bucket, fixed = by_type[m.type]
            val = fixed or m.value
            ok = (val in c[bucket]) if val is not None else bool(c[bucket])
            if not ok and m.type == "output" and val in ("puente", "drivers"):
                ok = bool({"puente", "drivers"} & c["outputs"])  # «¿por qué?» is the bridge of several groups or the drivers of one
            if not ok and m.type == "output" and val == "comparar":
                ok = _compares(plan)  # «compara X por Sub-CG» IS a grouped ranking; «X vs plan» IS a measure with a base
        if not ok:
            errs.append(
                _err(
                    "QV-05",
                    m.id,
                    f"La mención {m.id} («{m.label or m.value}») no se usa en el plan.",
                    "consúmela o decláralo ignorado por política",
                )
            )
    for num in (ctx.numbers or {}).values():
        used = any(isinstance(n, Threshold) and n.number == num.id for _, n, _s in walk(plan))
        if num.role == "count":
            used = used or any(
                isinstance(n, (Step, SetOrder)) and n.limit is not None and float(n.limit) == num.value
                for _, n, _s in walk(plan)
            )
            # «los cuatro KPIs: A, B, C y D»: the count is of what the plan LISTS, not a limit
            used = used or any(isinstance(n, Step) and len(n.measures) == num.value for _, n, _s in walk(plan))
        if not used and num.id not in ctx.ignored:
            errs.append(
                _err(
                    "QV-05",
                    num.id,
                    f"El número {num.id} ({num.value:g}) de la pregunta no se usa en el plan.",
                )
            )
    return errs


# ---------------------------------------------------------------- QV-06 perimeter provenance
def _atoms(n: Any) -> list[tuple[str, str, bool]]:
    """(key, human, accepts_generic) for the atoms of a PSet / PLens / PFilter."""
    if isinstance(n, PSet):
        if n.member is None:
            return [(f"set:{n.name}", n.name, False)]
        return [(f"set:{n.name}:{n.member}", f"{n.name}/{n.member}", True)]
    if isinstance(n, PLens):
        return [(f"lens:{n.lens}", n.lens, False)]
    if isinstance(n, PFilter):
        return [(f"filter:{n.dim}={v}", f"{n.dim} = {v}", False) for v in n.values]
    return []


def qv06(plan: Plan, cat: Catalog, ctx: ValidationContext) -> list[QVError]:
    if ctx.provenance is None:
        return []
    errs: list[QVError] = []
    for path, n, _ in walk(plan):
        for key, human, generic in _atoms(n):
            ok = key in ctx.provenance or (generic and key.rsplit(":", 1)[0] in ctx.provenance)
            if not ok and isinstance(n, PFilter):
                ok = f"filter:{n.dim}=*" in ctx.provenance
            if not ok:
                errs.append(
                    _err(
                        "QV-06",
                        path,
                        f"El átomo «{human}» del perímetro no sale de una mención, del foco, del contexto ni de la política.",
                    )
                )
    return errs


# ---------------------------------------------------------------- QV-07 / QV-09 units
def _cmp_unit(n: Cmp, cat: Catalog) -> str | None:
    m = n.measure
    return cat.effective_unit(m.key, (m.vs.base, m.vs.form) if m.vs else None)


def _threshold_issues(
    plan: Plan, cat: Catalog, ctx: ValidationContext
) -> Iterator[tuple[str, UnitError | QVError]]:
    for path, n, _ in walk(plan):
        if not isinstance(n, Cmp):
            continue
        unit = _cmp_unit(n, cat)
        if unit is None:
            continue  # QV-02 / QV-08 already say what is wrong with the measure
        kind = cat.threshold_kind(n.measure.key, (n.measure.vs.base, n.measure.vs.form) if n.measure.vs else None, unit)
        if ctx.level == "bound":
            t = n.threshold
            if t.unit is not None and t.unit != unit:
                code = "QV-07" if (t.unit in MONEY and unit in MONEY) else "QV-09"
                yield path, UnitError(code, f"El umbral va en {t.unit} y la medida en {unit}.")
        elif n.threshold.number is not None and ctx.numbers is not None and n.threshold.number in ctx.numbers:
            num = ctx.numbers[n.threshold.number]
            try:
                to_engine(num.value, num.unit, unit, kind)
            except UnitError as e:
                yield path, e


_MIXING_OUTPUTS = ("puente", "drivers", "contribucion", "composicion")


def qv07(plan: Plan, cat: Catalog, ctx: ValidationContext) -> list[QVError]:
    errs = [
        _err(e.code, f"{p}.threshold", e.message, e.hint)
        for p, e in _threshold_issues(plan, cat, ctx)
        if e.code == "QV-07"
    ]
    for i, s in enumerate(_steps(plan)):
        if s.output in _MIXING_OUTPUTS:
            cur = {
                cat.effective_unit(m.key, (m.vs.base, m.vs.form) if m.vs else None) for m in s.measures
            } & set(MONEY)
            if len(cur) > 1:
                errs.append(
                    _err(
                        "QV-07",
                        f"steps[{i}].measures",
                        "Un paso de composición o puente no puede combinar k$ con k€.",
                        "sepáralos en dos pasos",
                    )
                )
    return errs


def qv09(plan: Plan, cat: Catalog, ctx: ValidationContext) -> list[QVError]:
    return [
        _err(e.code, f"{p}.threshold", e.message, e.hint)
        for p, e in _threshold_issues(plan, cat, ctx)
        if e.code == "QV-09"
    ]


# ---------------------------------------------------------------- QV-08 relative measures
def qv08(plan: Plan, cat: Catalog, ctx: ValidationContext) -> list[QVError]:
    errs: list[QVError] = []
    for path, n, step in walk(plan):
        if not isinstance(n, MeasureSpec) or n.vs is None or not cat.has_measure(n.key):
            continue
        if step is not None and step.output == "sin_fuente":
            continue  # QV-22 decides whether the combination really is missing
        reason = cat.comparison_no_source(n.key)
        hint = "responde sin_fuente(measure_combo)" + (f": {reason}" if reason else "")
        kind = cat.measure_kind(n.key)
        if n.vs.form not in cat.kind_forms(kind):
            errs.append(
                _err(
                    "QV-08",
                    f"{path}.vs.form",
                    f"La forma «{n.vs.form}» no se admite para {n.key} (tipo {kind or 'sin tipo'}).",
                    hint,
                )
            )
        elif cat.comparison_target(n.key, n.vs.base, n.vs.form) is None:
            errs.append(
                _err(
                    "QV-08",
                    f"{path}.vs",
                    f"No hay {n.key} frente a {n.vs.base} en forma {n.vs.form} en el catálogo.",
                    hint,
                )
            )
    return errs


# ---------------------------------------------------------------- QV-10 / QV-11 group_by
def _axis_issues(axes: tuple[Axis, ...], path: str, cat: Catalog) -> list[QVError]:
    errs: list[QVError] = []
    if len(axes) > 2:
        errs.append(_err("QV-10", path, "Como mucho 2 ejes de agrupación."))
    keys = [(a.kind, a.name) for a in axes]
    if len(set(keys)) != len(keys):
        errs.append(_err("QV-10", path, "Un eje no se repite."))
    for i, a in enumerate(axes):
        if a.kind == "dim":
            d = cat.dimension(a.name)
            if d is not None and not d.groupable:
                errs.append(_err("QV-10", f"{path}[{i}]", f"«{a.name}» no es una agrupación válida."))
    return errs


def _requires_met(
    requires: tuple[tuple[str, str], ...], perimeters: list[Perimeter], cat: Catalog, ctx: ValidationContext
) -> bool:
    if not requires or ctx.mm_context:
        return True
    names = set().union(*(_perimeter_names(p) for p in perimeters)) if perimeters else set()
    ok_sets = cat.sets_matching(dict(requires))
    if names & ok_sets:
        return True
    # a PFilter already carrying the required value (bound level)
    for p in perimeters:
        for n in _consumed_by_perimeter(p):
            if isinstance(n, PFilter) and all(n.dim == d and v in n.values for d, v in requires):
                return True
    return False


def qv10(plan: Plan, cat: Catalog, ctx: ValidationContext) -> list[QVError]:
    errs: list[QVError] = []
    for i, s in enumerate(_steps(plan)):
        errs += _axis_issues(s.group_by, f"steps[{i}].group_by", cat)
        for j, a in enumerate(s.group_by):
            d = cat.dimension(a.name) if a.kind == "dim" else None
            if d and d.requires_filter and not _requires_met(d.requires_filter, [s.perimeter], cat, ctx):
                errs.append(
                    _err(
                        "QV-10",
                        f"steps[{i}].group_by[{j}]",
                        f"{a.name} solo es válido dentro de {', '.join(f'{k} = {v}' for k, v in d.requires_filter)} (K-059).",
                        "añade el perímetro Mid Market",
                    )
                )
    if isinstance(plan, Patch):
        for path, n, _ in walk(plan):
            if isinstance(n, SetGroupBy):
                errs += _axis_issues(n.group_by, f"{path}.group_by", cat)
    return errs


def qv11(plan: Plan, cat: Catalog, ctx: ValidationContext) -> list[QVError]:
    errs: list[QVError] = []
    for i, s in enumerate(_steps(plan)):
        dims = [cat.dimension(a.name) for a in s.group_by if a.kind == "dim"]
        if len(s.group_by) == 2:
            for d in dims:
                if d and d.hierarchy_kind == "cross" and not d.note:
                    errs.append(
                        _err(
                            "QV-11",
                            f"steps[{i}].group_by",
                            f"{d.name} es una jerarquía cruzada sin nota declarada: no se mezcla con otro eje (K-058).",
                        )
                    )
    return errs


# ---------------------------------------------------------------- per-output rules
def qv12(plan: Plan, cat: Catalog, ctx: ValidationContext) -> list[QVError]:
    return [
        _err("QV-12", f"steps[{i}]", "Un ranking necesita group_by u order.")
        for i, s in enumerate(_steps(plan))
        if s.output == "ranking" and not s.group_by and s.order is None
    ]


def _step_measure_keys(s: Step) -> list[str]:
    keys = [m.key for m in s.measures]
    keys += [n.measure.key for _, n, _s in walk(s.condition) if isinstance(n, Cmp)] if s.condition else []
    return keys


def qv13(plan: Plan, cat: Catalog, ctx: ValidationContext) -> list[QVError]:
    errs: list[QVError] = []
    for i, s in enumerate(_steps(plan)):
        p = f"steps[{i}].population"
        if s.output != "conteo":
            if s.population is not None:
                errs.append(_err("QV-13", p, "population solo se usa en un conteo."))
            continue
        if s.population is None:
            errs.append(_err("QV-13", p, "Un conteo necesita population (qué se cuenta)."))
        elif isinstance(s.population, Axis) and ctx.rows_asked:
            errs.append(  # the reader saw «cuántas filas»: counting clients is a different question that would read as the answer
                _err(
                    "QV-13",
                    p,
                    "La pregunta cuenta filas de Book1 y contar filas todavía no está construido: no se puede responder contando "
                    f"{s.population.name}.",
                )
            )
        elif isinstance(s.population, Axis):
            if (s.population.kind, s.population.name) not in cat.population_axes():
                errs.append(_err("QV-13", p, f"«{s.population.name}» no está en populations del catálogo."))
            else:
                pop = next(
                    v
                    for v in cat.sections.populations.values()
                    if v.axis and v.axis["kind"] == s.population.kind and v.axis["name"] == s.population.name
                )
                if pop.requires and not ctx.mm_context and pop.requires not in _perimeter_names(s.perimeter):
                    errs.append(
                        _err("QV-13", p, f"Contar {s.population.name} exige el perímetro {pop.requires}.")
                    )
        elif s.population == "rows" and not ROWS_POPULATION_BUILT:
            errs.append(  # the compiler, executor and conteo constructor only count an Axis: «1 de 1 grupos» (S075, S105)
                _err(
                    "QV-13",
                    p,
                    "Contar filas todavía no está construido: cuenta una dimensión de populations.",
                )
            )
        else:  # "rows"
            keys = _step_measure_keys(s)
            if not keys:
                errs.append(_err("QV-13", p, "Contar filas exige una medida que fije el tipo de fila."))
            for k in keys:
                if cat.has_measure(k) and len(cat.measure_row_types(k)) != 1:
                    errs.append(_err("QV-13", p, f"{k} no tiene un tipo de fila único (K-060)."))
    return errs


def _side_family(side: Perimeter, ctx: ValidationContext) -> tuple[str, str] | None:
    if isinstance(side, PMention) and side.reading is None and ctx.mentions and side.id in ctx.mentions:
        m = ctx.mentions[side.id]
        return (m.type, m.family) if m.family else None
    if isinstance(side, PFilter):
        return ("filter", side.dim)
    return None


def qv14(plan: Plan, cat: Catalog, ctx: ValidationContext) -> list[QVError]:
    errs: list[QVError] = []
    for i, s in enumerate(_steps(plan)):
        p = f"steps[{i}]"
        if s.output != "comparar":
            if s.sides is not None:
                errs.append(_err("QV-14", f"{p}.sides", "sides solo se usa en comparar."))
            continue
        if s.sides is None:
            errs.append(_err("QV-14", f"{p}.sides", "comparar necesita sides con 2–6 perímetros."))
            continue
        if not s.measures:
            errs.append(_err("QV-14", f"{p}.measures", "comparar necesita al menos una medida."))
        groups: dict[str, set[str]] = {}
        for side in s.sides.perimeters:
            f = _side_family(side, ctx)
            if f:
                groups.setdefault(f[0], set()).add(f[1])
        for typ, fams in groups.items():
            if len(fams) > 1:
                errs.append(
                    _err(
                        "QV-14",
                        f"{p}.sides",
                        f"Los lados vienen del mismo tipo de mención ({typ}) pero de dimensiones distintas ({', '.join(sorted(fams))}).",
                        "ligar todos a la misma familia (p. ej. Country)",
                    )
                )
    return errs


def qv15(plan: Plan, cat: Catalog, ctx: ValidationContext) -> list[QVError]:
    errs: list[QVError] = []
    for i, s in enumerate(_steps(plan)):
        if s.output not in ("puente", "drivers", "contribucion"):
            continue
        rel = [m for m in s.measures if m.vs is not None]
        if not rel:
            errs.append(
                _err(
                    "QV-15",
                    f"steps[{i}].measures",
                    f"{s.output} necesita una medida con base de comparación (vs).",
                )
            )
        for m in rel:
            kind = cat.measure_kind(m.key)
            if s.output == "puente" and kind != "amount":
                errs.append(
                    _err(
                        "QV-15", f"steps[{i}].measures", f"Un puente solo admite importes; {m.key} es {kind}."
                    )
                )
            if s.output == "contribucion" and kind not in ("amount", "pct_ratio"):
                errs.append(
                    _err(
                        "QV-15",
                        f"steps[{i}].measures",
                        f"Una contribución admite importes y ratios; {m.key} es {kind}.",
                    )
                )
    return errs


def qv16(plan: Plan, cat: Catalog, ctx: ValidationContext) -> list[QVError]:
    errs: list[QVError] = []
    for i, s in enumerate(_steps(plan)):
        if s.output != "composicion" or any(a.kind == "measure_axis" for a in s.group_by):
            continue
        for m in s.measures:
            target = cat.comparison_target(m.key, m.vs.base, m.vs.form) if m.vs else m.key
            if not target or not cat.is_additive(target):
                errs.append(
                    _err(
                        "QV-16",
                        f"steps[{i}].measures",
                        f"{m.key} no es aditiva: una composición solo reparte medidas aditivas.",
                    )
                )
    return errs


def qv17(plan: Plan, cat: Catalog, ctx: ValidationContext) -> list[QVError]:
    errs: list[QVError] = []
    quarters = (
        ctx.loaded_quarters
        if ctx.loaded_quarters is not None
        else frozenset(filter(None, [cat.time_loaded.get("quarter")]))
    )
    for i, s in enumerate(_steps(plan)):
        missing = s.time.period == "other" or (s.time.period == "q1" and "Q1" not in quarters)
        if missing and not (s.output == "sin_fuente" and s.no_source and s.no_source.reason == "period"):
            errs.append(
                _err(
                    "QV-17",
                    f"steps[{i}].time",
                    f"Periodo «{s.time.period}» sin datos cargados: la salida debe ser sin_fuente(period).",
                )
            )
    return errs


# ---------------------------------------------------------------- QV-18 / QV-19 references
def _refs(plan: Plan) -> Iterator[tuple[str, ResultRef, int | None]]:
    steps = _steps(plan)
    idx = {id(s): i for i, s in enumerate(steps)}
    for path, n, step in walk(plan):
        if isinstance(n, ResultRef):
            yield path, n, (idx[id(step)] if step is not None else None)


def qv18(plan: Plan, cat: Catalog, ctx: ValidationContext) -> list[QVError]:
    errs: list[QVError] = []
    for path, r, _ in _refs(plan):
        if (r.select == "nth") != (r.n is not None):
            errs.append(_err("QV-18", path, "select=nth lleva n, y n solo va con select=nth."))
        if (r.select == "named") != (r.mention is not None):
            errs.append(
                _err("QV-18", path, "select=named lleva mention, y mention solo va con select=named.")
            )
        if r.turn == 0 and isinstance(plan, Patch):
            errs.append(
                _err(
                    "QV-18",
                    path,
                    "Un parche no tiene pasos propios: la referencia debe apuntar a un turno anterior.",
                )
            )
        if r.turn < 0 and ctx.results is not None:
            cands = [x for x in ctx.results if x.turn == r.turn and (r.step == "last" or x.step == r.step)]
            res = max(cands, key=lambda x: x.step) if cands else None
            if res is None:
                errs.append(_err("QV-18", path, f"No hay resultado mostrado en el turno {r.turn}."))
                continue
            if res.n_rows <= 0:
                errs.append(_err("QV-18", path, "El resultado referenciado no tiene filas."))
            if r.select == "nth" and r.n is not None and r.n > res.n_rows:
                errs.append(_err("QV-18", path, f"Se pide la fila {r.n} y solo se mostraron {res.n_rows}."))
            if r.select == "named" and r.mention and ctx.mentions and r.mention in ctx.mentions:
                lab = fold(ctx.mentions[r.mention].label)
                if lab and lab not in {fold(x) for x in res.row_labels}:
                    errs.append(
                        _err(
                            "QV-18",
                            path,
                            f"«{ctx.mentions[r.mention].label}» no está entre las filas mostradas.",
                        )
                    )
            if ctx.load_id is not None and res.load_id is not None and res.load_id != ctx.load_id:
                errs.append(
                    _err(
                        "QV-18",
                        path,
                        "El resultado es de otra carga de datos.",
                        "§6.6: cambio de carga a mitad de conversación",
                    )
                )
    return errs


def qv19(plan: Plan, cat: Catalog, ctx: ValidationContext) -> list[QVError]:
    errs: list[QVError] = []
    steps = _steps(plan)
    ids = [s.id for s in steps]
    if len(set(ids)) != len(ids):
        errs.append(_err("QV-19", "steps", "Los ids de paso no se repiten."))
    for path, r, i in _refs(plan):
        if r.turn != 0 or i is None:
            continue
        if r.step == "last":
            if i == 0:
                errs.append(
                    _err("QV-19", path, "El primer paso no puede referenciar un paso anterior de este turno.")
                )
        elif r.step not in ids[:i]:
            errs.append(
                _err(
                    "QV-19",
                    path,
                    f"Un paso solo referencia pasos anteriores; {r.step} no lo es (sin ciclos).",
                )
            )
    return errs


# ---------------------------------------------------------------- QV-20…24 meta / definition / no_source / clarify / refusal
def qv20(plan: Plan, cat: Catalog, ctx: ValidationContext) -> list[QVError]:
    errs: list[QVError] = []
    for i, s in enumerate(_steps(plan)):
        p = f"steps[{i}]"
        if s.output != "meta":
            if s.meta is not None:
                errs.append(_err("QV-20", f"{p}.meta", "meta solo se usa con output meta."))
            continue
        if s.meta is None:
            errs.append(_err("QV-20", f"{p}.meta", "Una salida meta necesita MetaSpec."))
        elif (
            s.meta.source == "provenance"
            and s.meta.target is None
            and not (s.measures and not isinstance(s.perimeter, PAll))
        ):
            errs.append(
                _err("QV-20", f"{p}.meta", "provenance necesita un target o un perímetro con medida.")
            )
    return errs


def qv21(plan: Plan, cat: Catalog, ctx: ValidationContext) -> list[QVError]:
    errs: list[QVError] = []
    for i, s in enumerate(_steps(plan)):
        p = f"steps[{i}].definition"
        if s.output != "definicion":
            if s.definition is not None:
                errs.append(_err("QV-21", p, "definition solo se usa con output definicion."))
            continue
        if s.definition is None:
            errs.append(_err("QV-21", p, "Una definición necesita DefinitionSpec."))
            continue
        if s.measures:
            errs.append(
                _err(
                    "QV-21",
                    f"steps[{i}].measures",
                    "Una definición no lleva medidas: la respuesta serían palabras y las cifras del plan se perderían.",
                    "si la pregunta pide cifras (la diferencia de una medida, su valor), usa valor o comparar; si pide qué es algo, definicion sin medidas",
                )
            )
        term = s.definition.term
        if _MENTION_RE.match(term):
            if ctx.mentions is None or term not in ctx.mentions:
                continue
            m = ctx.mentions[term]
            term = m.value or m.label
        if cat.definable(term) is None:
            errs.append(
                _err(
                    "QV-21",
                    p,
                    f"«{term}» no tiene entrada en el glosario, los KPI ni las dimensiones.",
                    "responde sin_fuente(topic) con el término",
                )
            )
    return errs


def qv22(plan: Plan, cat: Catalog, ctx: ValidationContext) -> list[QVError]:
    errs: list[QVError] = []
    quarters = (
        ctx.loaded_quarters
        if ctx.loaded_quarters is not None
        else frozenset(filter(None, [cat.time_loaded.get("quarter")]))
    )
    for i, s in enumerate(_steps(plan)):
        p = f"steps[{i}].no_source"
        if s.output != "sin_fuente":
            if s.no_source is not None:
                errs.append(_err("QV-22", p, "no_source solo se usa con output sin_fuente."))
            continue
        ns = s.no_source
        if ns is None:
            errs.append(_err("QV-22", p, "sin_fuente necesita NoSource."))
            continue
        m = (ctx.mentions or {}).get(ns.mention) if ns.mention else None
        proven = False
        if ns.reason == "topic":
            proven = ns.topic is not None and cat.has_no_source_topic(ns.topic)
        elif ns.reason == "period":
            proven = s.time.period == "other" or (s.time.period == "q1" and "Q1" not in quarters)
        elif ns.reason == "measure_combo":
            proven = any(
                x.vs is not None
                and cat.has_measure(x.key)
                and (
                    x.vs.form not in cat.kind_forms(cat.measure_kind(x.key))
                    or cat.comparison_target(x.key, x.vs.base, x.vs.form) is None
                )
                for x in s.measures
            )
        elif ns.reason == "metric":
            proven = (
                m is not None and m.type == "metric" and (m.resolution == "none" or (m.value in cat.refused))
            )
        elif ns.reason == "entity":
            proven = m is not None and m.type in ENTITY_TYPES and m.resolution == "none"
        elif ns.reason == "unit":
            proven = ctx.unit_conflict
        if not proven:
            errs.append(
                _err(
                    "QV-22",
                    p,
                    f"El catálogo no prueba sin_fuente({ns.reason}): si las menciones resuelven a objetos con datos, se responde con datos.",
                    "HN-1…HN-6",
                )
            )
    return errs


def qv23(plan: Plan, cat: Catalog, ctx: ValidationContext) -> list[QVError]:
    errs: list[QVError] = []
    for i, s in enumerate(_steps(plan)):
        p = f"steps[{i}].clarify"
        if s.output != "aclarar":
            if s.clarify is not None:
                errs.append(_err("QV-23", p, "clarify solo se usa con output aclarar."))
            continue
        c = s.clarify
        if c is None:
            errs.append(_err("QV-23", p, "aclarar necesita un slot."))
            continue
        if ctx.clarify_allowed is not None and c.slot not in ctx.clarify_allowed:
            errs.append(
                _err(
                    "QV-23",
                    p,
                    f"La política no permite preguntar por «{c.slot}» (CL-1…CL-3).",
                    "responde con el supuesto",
                )
            )
        m = (ctx.mentions or {}).get(c.mention) if c.mention else None
        amb = cat.ambiguity(m.ambiguity) if m and m.ambiguity else None
        if amb is not None and amb.default not in (None, "none"):
            errs.append(
                _err(
                    "QV-23",
                    p,
                    f"La ambigüedad «{amb.id}» tiene defecto: no se pregunta, se responde con el supuesto.",
                )
            )
    return errs


def qv24(plan: Plan, cat: Catalog, ctx: ValidationContext) -> list[QVError]:
    if not isinstance(plan, Refusal):
        return []
    cue = any(m.type == "refusal_cue" for m in (ctx.mentions or {}).values())
    if ctx.guard_signal is None and not cue:
        return [
            _err(
                "QV-24",
                "policy",
                "Un rechazo necesita la señal de la guardia o una mención refusal_cue.",
                "se repara una vez",
            )
        ]
    return []


# ---------------------------------------------------------------- QV-25 caps
def perimeter_terms(p: Perimeter) -> int:
    """Upper bound of the terms in the signed normal form of §5.2 (single-dimension `not` counts as one request)."""
    if isinstance(p, PIntersect):
        out = 1
        for a in p.args:
            out *= perimeter_terms(a)
        return out
    if isinstance(p, PUnion):  # inclusion-exclusion over every non-empty subset
        ts = [perimeter_terms(a) for a in p.args]
        total = 0
        for r in range(1, len(ts) + 1):
            for sub in itertools.combinations(ts, r):
                prod = 1
                for t in sub:
                    prod *= t
                total += prod
        return total
    if isinstance(p, PNot):
        w = perimeter_terms(p.within)
        if isinstance(p.arg, (PFilter, PSet, PMention, PLens)):
            return w
        return w + w * perimeter_terms(p.arg)
    return 1


def qv25(plan: Plan, cat: Catalog, ctx: ValidationContext) -> list[QVError]:
    errs: list[QVError] = []
    hint = "aclarar(output): sugiere partir la pregunta"
    if isinstance(plan, Query) and len(plan.steps) > MAX_STEPS:
        errs.append(_err("QV-25", "steps", f"Más de {MAX_STEPS} pasos.", hint))
    total = 0
    for i, s in enumerate(_steps(plan)):
        if len(s.measures) > MAX_MEASURES:
            errs.append(_err("QV-25", f"steps[{i}].measures", f"Más de {MAX_MEASURES} medidas.", hint))
        pers = list(s.sides.perimeters) if s.sides else [s.perimeter]
        terms = sum(perimeter_terms(x) for x in pers)
        if any(perimeter_terms(x) > MAX_TERMS for x in pers):
            errs.append(
                _err(
                    "QV-25",
                    f"steps[{i}].perimeter",
                    f"El perímetro supera {MAX_TERMS} términos en forma normal.",
                    hint,
                )
            )
        total += terms
    if total > MAX_REQUESTS:
        errs.append(_err("QV-25", "steps", f"Se estiman {total} peticiones (máximo {MAX_REQUESTS}).", hint))
    return errs


# ---------------------------------------------------------------- QV-26 / QV-27 patches
def qv26(plan: Plan, cat: Catalog, ctx: ValidationContext) -> list[QVError]:
    if not isinstance(plan, Patch):
        return []
    if ctx.focus is None:
        return [_err("QV-26", "type", "No hay conversación previa: un parche necesita un foco.")]
    errs: list[QVError] = []
    for path, n, _ in walk(plan):
        if isinstance(n, SwapMention) and ctx.mentions is not None and n.new in ctx.mentions:
            if ctx.mentions[n.new].type not in ctx.focus_atom_types:
                errs.append(
                    _err(
                        "QV-26",
                        f"{path}.new",
                        "swap solo sustituye un átomo del mismo tipo de mención que el del foco.",
                    )
                )
    return errs


def qv27(plan: Plan, cat: Catalog, ctx: ValidationContext) -> list[QVError]:
    if not isinstance(plan, Patch) or ctx.apply_patch is None or ctx.focus is None:
        return []
    try:
        applied = ctx.apply_patch(ctx.focus, plan)
    except Exception as e:  # noqa: BLE001 - a patch that cannot be applied is a finding of the plan, never a fault
        err = getattr(
            e, "error", None
        )  # `PatchError` (qpl.patch imports this module: duck-typed, not imported)
        if not isinstance(err, QVError):
            raise
        return [_err("QV-27", f"patched.{err.path}".rstrip("."), err.message_es, err.hint)]
    inner = replace(
        ctx, level="bound", mentions=None, numbers=None, provenance=None, focus=None, apply_patch=None
    )
    for rule in _RULES:
        if rule in (qv26, qv27, qv28, qv29):
            continue
        errs = rule(applied, cat, inner)
        if errs:
            return [
                _err(
                    "QV-27", f"patched.{e.path}", f"Tras aplicar el parche: {e.message_es} ({e.code})", e.hint
                )
                for e in errs
            ]
    return []


# ---------------------------------------------------------------- QV-28 / QV-29
def qv28(plan: Plan, cat: Catalog, ctx: ValidationContext) -> list[QVError]:
    cue = any(
        m.type == "materiality_cue" and (m.value in (None, "include_small_accounts"))
        for m in (ctx.mentions or {}).values()
    )
    errs: list[QVError] = []
    client = "Master Client Level 1 Name"
    for path, n, step in walk(plan):
        if isinstance(n, Materiality) and n.exclude_small_accounts == "no":
            clients = step is None or (
                step.output == "ranking" and any(a.name == client for a in step.group_by)
            )
            if clients and not cue:
                errs.append(
                    _err(
                        "QV-28",
                        path,
                        "Incluir las pequeñas cuentas en un ranking de clientes exige pedirlo explícitamente.",
                        "«incluye las pequeñas cuentas»",
                    )
                )
    return errs


def qv29(plan: Plan, cat: Catalog, ctx: ValidationContext) -> list[QVError]:
    if not isinstance(plan, Query):
        return []
    ids = [s.id for s in plan.steps]
    errs = [_err("QV-29", "show", f"show nombra {x}, que no existe.") for x in plan.show if x not in ids]
    if len(set(plan.show)) != len(plan.show):
        errs.append(_err("QV-29", "show", "show no repite pasos."))
    shown = set(plan.show) or {ids[-1]}
    referenced: set[str] = set()
    for _, r, i in _refs(plan):
        if r.turn == 0 and i is not None:
            referenced.add(ids[i - 1] if r.step == "last" and i > 0 else r.step)
    for x in ids:
        if x not in shown and x not in referenced:
            errs.append(_err("QV-29", "show", f"El paso {x} ni se muestra ni lo usa otro paso."))
    return errs


_RULES: tuple[Callable[[Plan, Catalog, ValidationContext], list[QVError]], ...] = (
    qv02, qv03, qv04, qv05, qv06, qv07, qv08, qv09, qv10, qv11, qv12, qv13, qv14, qv15, qv16, qv17,
    qv18, qv19, qv20, qv21, qv22, qv23, qv24, qv25, qv26, qv27, qv28, qv29,
)  # fmt: skip
RULES = {f.__name__.upper().replace("QV", "QV-"): f for f in _RULES}


def parse(data: object) -> Plan | list[QVError]:
    """QV-01: the JSON meets the `TurnPlan` schema (extra=forbid, discriminators, ranges)."""
    try:
        return parse_turn_plan(data)
    except ValidationError as e:
        return [
            _err("QV-01", ".".join(str(x) for x in err["loc"]), err["msg"], err["type"]) for err in e.errors()
        ]
    except ValueError as e:  # malformed JSON text
        return [_err("QV-01", "", f"JSON no válido: {e}")]


def validate(
    plan: Plan | dict | str, catalog: Catalog, ctx: ValidationContext | None = None
) -> list[QVError]:
    """All findings of the first failing rule, in rule order; ``[]`` = valid. A dict / JSON text goes through QV-01 first."""
    parsed = parse(plan)
    if isinstance(parsed, list):
        return parsed
    ctx = ctx or ValidationContext()
    for rule in _RULES:
        errs = rule(parsed, catalog, ctx)
        if errs:
            return errs
    return []
