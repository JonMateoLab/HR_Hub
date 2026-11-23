"""Applying a `Patch` to the focus: `apply_patch(focus, patch) -> Query` (design §6.3, QV-26 / QV-27).

A patch is a list of small operations that each touch ONE hole of the focus `Query` (measures, `vs`, one perimeter atom,
group_by, condition, order, output, materiality, or the whole perimeter by a row the user was shown). Applying it is a
pure, deterministic function of (focus, patch, what the resolver bound, what was shown): no LLM, no data access. The
result is canonical (QV-30) and goes back through QV-02…QV-25 as QV-27 (`ValidationContext.apply_patch`, built by
`patch_hook`).

What the applier needs besides the focus, and why it is passed in instead of looked up:
  - `atoms`   mention id -> `BoundAtom`: the bound perimeter node the resolver gave a mention of THIS turn (`bind.py`
              owns that mapping; a swap needs to know WHICH focus atom the new one replaces: same dimension, same set,
              same lens, or an explicit `replaces` for a re-read («Transportation» as MM-Cluster replaces the Cluster atom).
  - `state`   the rows SHOWN to the user, so «el segundo» is the second row on screen (§6.3), never a re-run (v2's
              `_drill` took the first row of a table as a perimeter; here a row is only ever read from `ShownResult.rows`).
  - `catalog` forms a measure admits (a margin vs plan goes in pp, §6.3 «¿y el margen?»), engine units for `0` thresholds.

Errors are `PatchError` carrying a `QVError` (QV-18 stale / missing rows, QV-26 no equivalent atom, QV-27 anything else):
the pipeline calls `apply_patch` itself (it needs the new focus anyway) and turns the error into the usual repair or
clarification; `patch_hook` is only the validator's second look and does not raise after a first successful apply.

`pop` is NOT handled here: which focus a patch applies to (`stack[-pop]`) is a state decision (`ConversationState`).

TRACE: docs/design/18-CONSULTA-V3-DESIGN.md §6.3, §3.3 QV-26/QV-27, QV-30; ADR-0038
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from app.agents.consulta.semantic import fold
from app.agents.consulta.v4.qpl.canonical import canonical
from app.agents.consulta.v4.qpl.catalog import Catalog, load_catalog
from app.agents.consulta.v4.qpl.schema import (
    AddCondition,
    AddMeasure,
    And,
    Cmp,
    CompareWith,
    Cond,
    InRef,
    MeasureSpec,
    Narrow,
    Not,
    Or,
    Order,
    PAll,
    Patch,
    Perimeter,
    PFilter,
    PIntersect,
    PLens,
    PMention,
    PNot,
    PRef,
    PSet,
    PUnion,
    Query,
    ReplaceMeasure,
    ResultRef,
    SetCondition,
    SetGroupBy,
    SetMateriality,
    SetMeasures,
    SetOrder,
    SetOutput,
    SetPerimeter,
    SetVs,
    Sides,
    Step,
    SwapMention,
    Threshold,
    Vs,
    Widen,
)
from app.agents.consulta.v4.qpl.schema import Focus as FocusOp
from app.agents.consulta.v4.qpl.validate import QVError

if TYPE_CHECKING:  # the state imports this package for `canonical`; only the type is needed here
    from app.agents.consulta.v4.state.model import ConversationState, ShownResult

CLIENT_DIM = "Master Client Level 1 Name"
_SMALL_SETS = {"small_accounts": "exclude_small_accounts", "not_assigned": "exclude_not_assigned"}


class PatchError(Exception):
    """A patch that cannot be applied; `.error` is the finding the repair prompt / the clarification uses."""

    def __init__(self, code: str, message: str, hint: str = "", path: str = "ops"):
        super().__init__(message)
        self.error = QVError(code, path, message, hint)


@dataclass(frozen=True)
class BoundAtom:
    """What the resolver bound a mention to, as a perimeter node, plus how it relates to the focus's atoms.

    `family` is `atom_family` of the node (`filter:<dim>`, `set:<name>`, `lens:<lens>`); `replaces` lists further
    families the node supersedes (a re-read: plain Cluster replaces MM-Cluster AND the Segment filter it dragged in)."""

    perimeter: Perimeter
    family: str
    replaces: frozenset[str] = field(default_factory=frozenset)


# ---------------------------------------------------------------- perimeter helpers
def atom_family(p: Perimeter) -> str | None:
    if isinstance(p, PFilter):
        return f"filter:{p.dim}"
    if isinstance(p, PSet):
        return f"set:{p.name}"
    if isinstance(p, PLens):
        return f"lens:{p.lens}"
    return None


def perimeter_atoms(p: Perimeter) -> list[Perimeter]:
    """Leaf atoms (filter / set / lens / ref / mention / all) of a perimeter tree."""
    if isinstance(p, (PUnion, PIntersect)):
        return [a for x in p.args for a in perimeter_atoms(x)]
    if isinstance(p, PNot):
        return [*perimeter_atoms(p.within), *perimeter_atoms(p.arg)]
    return [p]


def families_of(p: Perimeter) -> frozenset[str]:
    return frozenset(f for a in perimeter_atoms(p) if (f := atom_family(a)) is not None)


def focus_atom_types(query: Query) -> frozenset[str]:
    """Mention types of the focus perimeter's atoms, as QV-26 compares them with `swap.new` (P0's `MentionInfo.type`)."""
    out: set[str] = set()
    for s in query.steps:
        for a in perimeter_atoms(s.perimeter):
            if isinstance(a, PFilter):
                out.add("client" if a.dim == CLIENT_DIM else "dim_value")
            elif isinstance(a, PSet):
                out.add("block" if a.name == "responsable_block" else "set")
            elif isinstance(a, PLens):
                out.add("lens")
    return frozenset(out)


def is_single_group(p: Perimeter, cat: Any = None) -> bool:
    """The perimeter is ONE group (a client, a Sub-CG, a block member): «¿por qué?» explains drivers, not a bridge.
    With the catalog, a WHOLE named set that pins one value of one dimension («Top Client» = the Sub-CG of that name, «pequeñas
    cuentas», «Mid Market») is one group too: a bridge by that same dimension would be one bar (golden G35)."""
    atoms_ = [a for a in perimeter_atoms(p) if not isinstance(a, PAll)]
    return bool(atoms_) and all(
        (isinstance(a, PFilter) and len(a.values) == 1)
        or (isinstance(a, PSet) and (a.member is not None or _pins_one_value(a, cat)))
        for a in atoms_
    )


def _pins_one_value(a: PSet, cat: Any) -> bool:
    info = cat.named_set(a.name) if cat is not None else None
    return info is not None and info.dim is not None and len(info.values) == 1


def _map_perimeter(p: Perimeter, fn: Callable[[Perimeter], Perimeter]) -> Perimeter:
    """Rebuild a perimeter with `fn` applied to every leaf atom."""
    if isinstance(p, PUnion):
        return p.model_copy(update={"args": tuple(_map_perimeter(a, fn) for a in p.args)})
    if isinstance(p, PIntersect):
        return p.model_copy(update={"args": tuple(_map_perimeter(a, fn) for a in p.args)})
    if isinstance(p, PNot):
        return p.model_copy(update={"arg": _map_perimeter(p.arg, fn), "within": _map_perimeter(p.within, fn)})
    return fn(p)


def _sub_mentions(p: Perimeter, atoms: Mapping[str, BoundAtom] | None) -> Perimeter:
    """A TurnPlan perimeter carried by a patch (`PMention`) becomes the bound node of that mention."""
    if atoms is None:
        return p

    def leaf(a: Perimeter) -> Perimeter:
        if isinstance(a, PMention):
            if a.id not in atoms:
                raise PatchError("QV-27", f"La mención {a.id} no está ligada: el parche no puede aplicarse.")
            return atoms[a.id].perimeter
        return a

    return _map_perimeter(p, leaf)


# ---------------------------------------------------------------- measure helpers
def fit_vs(key: str, vs: Vs, cat: Catalog) -> Vs | None:
    """`vs` as the measure `key` admits it: the same form if the catalog maps it, else the first form its kind admits
    (a margin vs plan goes in pp, a multiple in abs); None when the combination has no source at all (QV-08)."""
    if cat.comparison_target(key, vs.base, vs.form):
        return vs
    for form in cat.kind_forms(cat.measure_kind(key)):
        if cat.comparison_target(key, vs.base, form):
            return Vs(base=vs.base, form=form)  # type: ignore[arg-type]
    return None


def _rw_cond(c: Cond | None, fn: Callable[[MeasureSpec], MeasureSpec]) -> Cond | None:
    if c is None or isinstance(c, InRef):
        return c
    if isinstance(c, Cmp):
        return c.model_copy(update={"measure": fn(c.measure)})
    if isinstance(c, (And, Or)):
        return c.model_copy(update={"args": tuple(_rw_cond(a, fn) for a in c.args)})
    if isinstance(c, Not):
        return c.model_copy(update={"arg": _rw_cond(c.arg, fn)})
    return c


def _dedupe(ms: list[MeasureSpec]) -> tuple[MeasureSpec, ...]:
    seen: list[MeasureSpec] = []
    for m in ms:
        if m not in seen:
            seen.append(m)
    return tuple(seen)


def _rw_measures(step: Step, fn: Callable[[MeasureSpec], MeasureSpec]) -> Step:
    """Apply `fn` to every measure of the step: the list, the order key and the measures inside the condition."""
    upd: dict = {
        "measures": _dedupe([fn(m) for m in step.measures]),
        "condition": _rw_cond(step.condition, fn),
    }
    if step.order is not None and isinstance(step.order.by, MeasureSpec):
        upd["order"] = step.order.model_copy(update={"by": fn(step.order.by)})
    return step.model_copy(update=upd)


def _zero_unit(c: Cond | None, cat: Catalog) -> Cond | None:
    """A recogniser's `value: 0` threshold has no unit; the bound plan needs the engine unit of its measure (QV-03)."""
    if c is None or isinstance(c, InRef):
        return c
    if isinstance(c, Cmp):
        t = c.threshold
        if t.value is not None and t.unit is None:
            m = c.measure
            unit = cat.effective_unit(m.key, (m.vs.base, m.vs.form) if m.vs else None)
            if unit in ("k$", "k€", "ratio", "pp", "months", "count"):
                return c.model_copy(update={"threshold": Threshold(value=t.value, unit=unit)})
        return c
    if isinstance(c, (And, Or)):
        return c.model_copy(update={"args": tuple(_zero_unit(a, cat) for a in c.args)})
    if isinstance(c, Not):
        return c.model_copy(update={"arg": _zero_unit(c.arg, cat)})
    return c


def zero_unit(c: Cond, cat: Catalog) -> Cond:
    """`_zero_unit` for a recogniser that builds a `Query` (not a patch) with a «> 0» / «< 0» condition."""
    return _zero_unit(c, cat)  # type: ignore[return-value]


# ---------------------------------------------------------------- operations
def _replace_measure(step: Step, op: ReplaceMeasure, cat: Catalog) -> Step:
    if not step.measures:
        raise PatchError("QV-27", "El foco no tiene medidas que sustituir.")
    old = op.old or step.measures[0].key
    if all(m.key != old for m in step.measures):
        raise PatchError("QV-27", f"La medida «{old}» no está en la pregunta vigente.")
    new = op.new

    def fn(m: MeasureSpec) -> MeasureSpec:
        if m.key != old:
            return m
        vs = (new.vs or fit_vs(new.key, m.vs, cat)) if m.vs else None
        return MeasureSpec(key=new.key, variant=new.variant, vs=vs)

    out = _rw_measures(step, fn)
    order = out.order
    if (
        order is not None
        and isinstance(order.by, MeasureSpec)
        and isinstance(step.order.by, MeasureSpec)  # type: ignore[union-attr]
        and step.order.by.key == old  # type: ignore[union-attr]
    ):
        return out.model_copy(
            update={"order": order.model_copy(update={"dir": _kept_dir(step.order, order.by)})}  # type: ignore[arg-type]
        )
    return out


def _kept_dir(old: Order, new_by: MeasureSpec) -> str:
    """The direction after the order key changed: kept inside one kind of measure (variation / level); across kinds the
    natural order of §6.3 (a variation reads worst first = asc, a level biggest first = desc)."""
    old_by = old.by
    if isinstance(old_by, MeasureSpec) and (old_by.vs is None) == (new_by.vs is None):
        return old.dir
    return "asc" if new_by.vs is not None else "desc"


def _follow_order(step: Step, measures: tuple[MeasureSpec, ...]) -> Step:
    """`set_measures` on a ranking: the order follows the measure the user now asks about.

    «y el missing rev?» after a ranking by a variation keeps the ranking (§6.3, replace_measure) and the answer must be
    ordered by what it SHOWS: left alone, the order key would stay a measure that is no longer on the page (the rows
    are the worst by Revenue vs plan, shown as Missing Revenues, headlined «menor Revenue vs plan»). A measure still
    shown keeps the order. Otherwise the order goes to the first new measure of the same kind (variation with
    variation, level with level) and keeps its direction; across kinds the natural order of §6.3 applies: a variation
    reads worst first (asc), a level biggest first (desc)."""
    out = step.model_copy(update={"measures": measures})
    order = step.order
    if not measures or order is None or not isinstance(order.by, MeasureSpec):
        return out
    by = order.by
    if any(m.key == by.key and m.variant == by.variant for m in measures):
        return out
    same_kind = next((m for m in measures if (m.vs is None) == (by.vs is None)), None)
    new_by = same_kind or measures[0]
    direction = _kept_dir(order, new_by)
    return out.model_copy(update={"order": order.model_copy(update={"by": new_by, "dir": direction})})


def _set_vs(step: Step, op: SetVs, cat: Catalog) -> Step:
    if not step.measures:
        raise PatchError("QV-27", "El foco no tiene medidas a las que cambiar la comparación.")
    out: list[MeasureSpec] = []
    fitted_any = False
    for key, variant in dict.fromkeys((m.key, m.variant) for m in step.measures):
        had_level = any(m.key == key and m.variant == variant and m.vs is None for m in step.measures)
        fitted = fit_vs(key, op.vs, cat) if op.vs else None
        if op.vs is None or had_level or fitted is None:
            out.append(MeasureSpec(key=key, variant=variant))
        if fitted is not None:
            out.append(MeasureSpec(key=key, variant=variant, vs=fitted))
            fitted_any = True
    if op.vs is not None and not fitted_any:
        raise PatchError(
            "QV-08",
            f"«{step.measures[0].key}» no tiene comparación {op.vs.base}/{op.vs.form} en el catálogo.",
        )

    def fn(m: MeasureSpec) -> MeasureSpec:
        if m.vs is None:
            return m
        if op.vs is None:
            return MeasureSpec(key=m.key, variant=m.variant)
        return MeasureSpec(key=m.key, variant=m.variant, vs=fit_vs(m.key, op.vs, cat) or m.vs)

    base = _rw_measures(step.model_copy(update={"measures": ()}), fn)
    return base.model_copy(update={"measures": _dedupe(out)})


def _swap(step: Step, op: SwapMention, atoms: Mapping[str, BoundAtom] | None) -> Step:
    atom = (atoms or {}).get(op.new)
    if atom is None:
        raise PatchError("QV-27", f"La mención {op.new} no está ligada: no se puede sustituir el átomo.")
    if step.sides is not None:
        raise PatchError("QV-26", "«¿y X?» sobre una comparación es ambiguo: ¿en qué lado?")
    fams = {atom.family, *atom.replaces}
    seen = {"n": 0}

    def leaf(a: Perimeter) -> Perimeter:
        if atom_family(a) in fams:
            seen["n"] += 1
            return (
                atom.perimeter if seen["n"] == 1 else PAll()
            )  # the later same-family atoms fold into the first
        return a

    new = _map_perimeter(step.perimeter, leaf)
    if not seen["n"]:
        raise PatchError(
            "QV-26", "swap solo sustituye un átomo del mismo tipo que el del foco, y no hay uno equivalente."
        )
    return step.model_copy(update={"perimeter": new})


def _narrow(cur: Perimeter, p: Perimeter) -> Perimeter:
    return p if isinstance(cur, PAll) else PIntersect(args=(cur, p))


def _small_set(p: Perimeter) -> str | None:
    return p.name if isinstance(p, PSet) and p.member is None and p.name in _SMALL_SETS else None


def _exclude(step: Step, p: Perimeter) -> Step:
    """`not(p) within perimeter`. A client ranking already drops small accounts and Not Assigned by policy (CL / HN),
    so there the exclusion is the materiality flag, not a different perimeter (v2 qset M29.T3: same ranking, said so)."""
    name = _small_set(p)
    if name and step.output == "ranking" and any(a.name == CLIENT_DIM for a in step.group_by):
        mat = step.materiality.model_copy(update={_SMALL_SETS[name]: "yes"})
        return step.model_copy(update={"materiality": mat})
    cur = step.perimeter
    if isinstance(cur, PNot) and cur.arg == p:
        return step  # already excluded
    inner = PNot(arg=p) if isinstance(cur, PAll) else PNot(arg=p, within=cur)
    return step.model_copy(update={"perimeter": inner})


def _and(cur: Cond | None, new: Cond) -> Cond:
    if cur is None or cur == new:
        return new
    if isinstance(cur, And) and len(cur.args) < 4:
        return And(args=(*cur.args, new))
    return And(args=(cur, new))


def _skip_keys(cat: Catalog) -> frozenset[str]:
    return frozenset(v for n in _SMALL_SETS for v in (cat.named_set(n).values if cat.named_set(n) else ()))


def _row_perimeter(res: ShownResult, row: tuple, cat: Catalog) -> Perimeter:
    """The perimeter of one shown row: its key, dimension by dimension, as filters (a block as `PSet`)."""
    parts: list[Perimeter] = []
    for dim, key in zip(res.group_dims, row, strict=False):
        s = cat.named_set(dim)
        if s is not None and s.groupable:
            if key is None:
                raise PatchError("QV-18", "La fila elegida no tiene bloque.")
            parts.append(PSet(name=dim, member=key))
        elif cat.dimension(dim) is not None:
            parts.append(PFilter(dim=dim, values=(key,)))
        else:
            raise PatchError("QV-18", f"Una fila agrupada por «{dim}» no puede ser un perímetro.")
    if not parts:
        raise PatchError("QV-18", "El resultado referenciado no tiene filas agrupadas.")
    return parts[0] if len(parts) == 1 else PIntersect(args=tuple(parts))


def _scoped(res: ShownResult, row: Perimeter) -> Perimeter:
    """The row inside the scope the rows were computed in: «el segundo» of a list of LS clients is that client WITHIN LS
    (the figure the user compares with the list), and a filter of the old scope on the row's own dimension gives way to it."""
    fams = families_of(row)
    kept = _map_perimeter(res.perimeter, lambda a: PAll() if atom_family(a) in fams else a)
    return _narrow(kept, row)


def resolve_ref(
    ref: ResultRef,
    state: ConversationState | None,
    cat: Catalog,
    atoms: Mapping[str, BoundAtom] | None = None,
) -> Perimeter:
    """The perimeter a reference to shown rows stands for (§6.3 «el segundo» / «el último» / «ese» / «el peor»)."""
    if state is None:
        return PRef(ref=ref)  # not resolvable here: bind.py / the pipeline resolves it with the state
    if ref.turn >= 0:
        raise PatchError("QV-18", "Un parche solo puede referirse a un turno anterior.")
    wanted = state.turn_seq + 1 + ref.turn
    cands = [r for r in state.results if r.turn_seq == wanted and (ref.step == "last" or r.step == ref.step)]
    if not cands:
        raise PatchError("QV-18", f"No hay resultado mostrado en el turno {ref.turn}.")
    res = cands[-1]
    if res.load_id != state.load_id:
        raise PatchError(
            "QV-18",
            "El resultado es de otra carga de datos.",
            "§6.6: cambio de carga a mitad de conversación",
        )
    rows = list(res.rows)
    if not rows:
        raise PatchError("QV-18", "El resultado referenciado no tiene filas.")
    skip = _skip_keys(cat)
    real = [r for r in rows if not any(k in skip for k in r if k is not None)]
    pick: tuple | None
    if ref.select == "nth":
        if ref.n is None or ref.n > len(rows):
            raise PatchError("QV-18", f"Se pide la fila {ref.n} y solo se mostraron {len(rows)}.")
        pick = rows[ref.n - 1]
    elif ref.select == "last":
        pick = rows[-1]
    elif ref.select == "first":
        pick = (real or rows)[0]
    elif ref.select in ("worst", "best"):
        if res.order_dir not in ("asc", "desc") or not real:
            raise PatchError(
                "QV-18", "No sé en qué orden se mostraron las filas: no puedo decir cuál es el peor."
            )
        low_first = res.order_dir == "asc"
        pick = real[0] if (ref.select == "worst") == low_first else real[-1]
    elif ref.select == "named":
        lab = None
        if ref.mention and atoms and ref.mention in atoms:
            leaf = perimeter_atoms(atoms[ref.mention].perimeter)[0]
            lab = leaf.values[0] if isinstance(leaf, PFilter) and leaf.values else None
        if lab is None:
            raise PatchError("QV-18", "No sé a qué fila se refiere «ese».")
        pick = next((r for r in rows if any(k is not None and fold(k) == fold(lab) for k in r)), None)
        if pick is None:
            raise PatchError("QV-18", f"«{lab}» no está entre las filas mostradas.")
    else:  # all: every shown row of a one-axis result (a dimension or a block set), as one perimeter
        return _scoped(res, rows_atom(res, [r[0] for r in rows], cat))
    return _scoped(res, _row_perimeter(res, pick, cat))


def scoped_rows(res: ShownResult, keys: Sequence[str | None], cat: Catalog) -> Perimeter:
    """Some rows of a shown result, as the perimeter they stand for INSIDE the scope they were computed in."""
    return _scoped(res, rows_atom(res, keys, cat))


def listable_axis(dims: Sequence[str], cat: Catalog) -> bool:
    """One axis whose rows a perimeter can name again: a catalog dimension, or a groupable named set (the blocks)."""
    if len(dims) != 1:
        return False
    s = cat.named_set(dims[0])
    return cat.dimension(dims[0]) is not None or (s is not None and s.groupable)


def rows_atom(res: ShownResult, keys: Sequence[str | None], cat: Catalog) -> Perimeter:
    """Some rows of a one-axis result as ONE perimeter atom: a filter on the dimension, or the union of the block members
    (a union takes 4 arguments at most, so seven blocks nest). The rows are the user's, never a re-run."""
    if not listable_axis(res.group_dims, cat):
        raise PatchError(
            "QV-18", "«todos» solo se puede resolver sobre un resultado agrupado por una dimensión."
        )
    dim = res.group_dims[0]
    ks = tuple(dict.fromkeys(keys))
    if not ks:
        raise PatchError("QV-18", "No queda ninguna fila mostrada sobre la que operar.")
    nset = cat.named_set(dim)
    if nset is None or not nset.groupable:
        return PFilter(dim=dim, values=ks)
    if None in ks:
        raise PatchError("QV-18", "Una de las filas no tiene bloque.")
    atoms: list[Perimeter] = [PSet(name=dim, member=k) for k in ks]  # type: ignore[arg-type]
    while len(atoms) > 1:
        atoms = [
            PUnion(args=tuple(atoms[i : i + 4])) if len(atoms[i : i + 4]) > 1 else atoms[i]
            for i in range(0, len(atoms), 4)
        ]
    return atoms[0]


# ---------------------------------------------------------------- the applier
def _target(q: Query) -> int:
    """Index of the step a patch edits: the one the user sees (last of `show`, else the last step)."""
    sid = q.show[-1] if q.show else q.steps[-1].id
    return next(i for i, s in enumerate(q.steps) if s.id == sid)


def apply_patch(
    focus: Query,
    patch: Patch,
    *,
    state: ConversationState | None = None,
    atoms: Mapping[str, BoundAtom] | None = None,
    catalog: Catalog | None = None,
) -> Query:
    """The canonical `Query` that results from applying `patch.ops`, in order, to the shown step of `focus`."""
    cat = catalog or load_catalog()
    i = _target(focus)
    step = focus.steps[i]
    for k, op in enumerate(patch.ops):
        try:
            step = _apply_op(step, op, state, atoms, cat)
        except PatchError as e:
            raise PatchError(e.error.code, e.error.message_es, e.error.hint, path=f"ops[{k}]") from e
    steps = (*focus.steps[:i], step, *focus.steps[i + 1 :])
    return canonical(focus.model_copy(update={"steps": steps}))  # type: ignore[return-value]


def _apply_op(
    step: Step, op, state: ConversationState | None, atoms: Mapping[str, BoundAtom] | None, cat: Catalog
) -> Step:
    if isinstance(op, SetMeasures):
        return _follow_order(step, _dedupe(list(op.measures)))
    if isinstance(op, ReplaceMeasure):
        return _replace_measure(step, op, cat)
    if isinstance(op, AddMeasure):
        return step.model_copy(update={"measures": _dedupe([*step.measures, op.measure])})
    if isinstance(op, SetVs):
        return _set_vs(step, op, cat)
    if isinstance(op, SwapMention):
        return _swap(step, op, atoms)
    if isinstance(op, SetPerimeter):
        return step.model_copy(update={"perimeter": _sub_mentions(op.perimeter, atoms)})
    if isinstance(op, Narrow):
        return step.model_copy(
            update={"perimeter": _narrow(step.perimeter, _sub_mentions(op.perimeter, atoms))}
        )
    if isinstance(op, Widen):
        return _exclude(step, _sub_mentions(op.perimeter, atoms))
    if isinstance(op, CompareWith):
        return _compare_with(step, op, atoms)
    if isinstance(op, SetGroupBy):
        return step.model_copy(update={"group_by": op.group_by})
    if isinstance(op, SetCondition):
        return step.model_copy(update={"condition": _zero_unit(op.condition, cat)})
    if isinstance(op, AddCondition):
        return step.model_copy(update={"condition": _and(step.condition, _zero_unit(op.condition, cat))})
    if isinstance(op, SetOrder):
        return _set_order(step, op.order, op.limit)
    if isinstance(op, SetOutput):
        return _set_output(step, op.output)
    if isinstance(op, FocusOp):
        return step.model_copy(update={"perimeter": resolve_ref(op.ref, state, cat, atoms)})
    if isinstance(op, SetMateriality):
        return step.model_copy(update={"materiality": op.materiality})
    raise PatchError("QV-27", f"Operación de parche desconocida: {type(op).__name__}.")  # pragma: no cover


def _compare_with(step: Step, op: CompareWith, atoms: Mapping[str, BoundAtom] | None) -> Step:
    """The focus perimeter and the named one as the two sides of a `comparar` (more sides when it already is one)."""
    other = _sub_mentions(op.perimeter, atoms)
    if step.output == "comparar" and step.sides is not None:
        sides = (*step.sides.perimeters, other)
        if len(sides) > 6:
            raise PatchError("QV-27", "Una comparación admite como mucho 6 lados.")
        return step.model_copy(update={"sides": step.sides.model_copy(update={"perimeters": sides})})
    if (
        step.group_by
        or step.output not in ("valor", "ranking", "composicion")
        or isinstance(step.perimeter, PAll)
    ):
        raise PatchError(
            "QV-27", "«compáralo con» necesita una cifra con perímetro propio: emite una consulta nueva."
        )
    return step.model_copy(
        update={
            "output": "comparar",
            "sides": Sides(perimeters=(step.perimeter, other), winner="none"),
            "perimeter": PAll(),
            "order": None,
            "limit": None,
            "condition": None,
        }
    )


def _set_order(step: Step, order: Order | None, limit: int | None) -> Step:
    """`limit=None` CLEARS the limit (C1.3 «solo los negativos» lists every one that meets it); a recogniser that must
    keep the limit writes it out. On a `comparar` the order is the winner: asc = the worst (min), desc = the best (max)."""
    upd: dict = {"order": order, "limit": limit}
    if step.output == "comparar" and step.sides is not None and order is not None:
        upd["sides"] = step.sides.model_copy(update={"winner": "min" if order.dir == "asc" else "max"})
        if not isinstance(order.by, str) and order.by in step.measures and step.measures[0] != order.by:
            upd["measures"] = (
                order.by,
                *[m for m in step.measures if m != order.by],
            )  # the winner follows the FIRST measure
    return step.model_copy(update=upd)


def _set_output(step: Step, output: str) -> Step:
    if output == "comparar" and step.sides is None:
        raise PatchError("QV-27", "«comparar» necesita los lados: emite una consulta nueva, no un parche.")
    upd: dict = {"output": output}
    if (
        output == "valor"
    ):  # one figure has no order or limit: «el segundo, ¿cuánto backlog tiene?» (C1.4) leaves none behind
        upd.update(order=None, limit=None)
    return step.model_copy(update=upd)


def patch_hook(
    *,
    state: ConversationState | None = None,
    atoms: Mapping[str, BoundAtom] | None = None,
    catalog: Catalog | None = None,
) -> Callable[[Query, Patch], Query]:
    """The `ValidationContext.apply_patch` callable (QV-27): the same application, closed over this turn's evidence."""

    def hook(focus: Query, patch: Patch) -> Query:
        return apply_patch(focus, patch, state=state, atoms=atoms, catalog=catalog)

    return hook
