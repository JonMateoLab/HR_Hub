"""Post-ops in the fixed order of design §5.3: significance, condition, materiality, order, limit.

(Step 1, KPIs on the sums of the group, is done by the executor while it assembles the rows: this module starts from
rows whose `cells` already hold the engine values.)

The order is a contract, not a convenience: a condition on a ratio is evaluated on the SIGNIFICANT rows (a ratio
over a tiny base is n/s and does not meet it), the materiality exclusions are named with their figure, ordering
breaks ties by label and then by first appearance in Book1 so two runs list the same rows in the same order, and the
limit never truncates silently: `matched_total` and `universe_total` are always kept.

TRACE: docs/design/18-CONSULTA-V3-DESIGN.md §5.3; K-074, ADR-0014, ADR-0027; v2 `meets`, `is_small_accounts`
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from app.agents.consulta.v4.compile.compiler import CLIENT_DIM, CompiledStep
from app.agents.consulta.v4.compile.measures import ResolvedMeasure, evaluator
from app.agents.consulta.v4.execute.model import Cell, Exclusion, ResultRow
from app.agents.consulta.v4.policy.rules import cl6_complete
from app.agents.consulta.v4.qpl.catalog import Catalog
from app.agents.consulta.v4.qpl.schema import And, Cmp, InRef, MeasureSpec, Not, Or, Order
from app.agents.diagnostico.engine import fmt_num
from app.analysis.display_precision import zero_band
from app.engine.decompose import DISPLAY_TOL as ZERO_BAND  # noqa: N811  # «== 0» means |x| < 0,005 (v2 `meets`)
from app.engine.decompose import is_unmapped
from app.engine.kpis import COLUMN_CURRENCY

DEFAULT_RANK_N = 5
LIST_CAP = 50  # a threshold / count question lists up to this many (the count is always given)
DETAIL_MAX = 60
ANALYTIC = ("puente", "contribucion", "drivers")
_BIG = float("inf")


@dataclass(frozen=True)
class Params:
    """Thresholds of the significance rules, each with ITS unit: a k€ base is never compared with a k$ threshold.

    rank_min_base      k$  materiality floor for ratios whose denominator is in k$ (Revenue, Sales, plans)
    rank_min_base_eur  k€  the same floor for denominators in k€ (Prior Year); None = not configured -> a k€ base raises
    gilc_min_py        k€  smallest Prior Year base that supports a GILC%
    gilc_max_abs       ratio  |GILC| above it is n/s (PENDIENTE de validar con el controller)
    """

    rank_min_base: float
    gilc_max_abs: float
    gilc_min_py: float
    rank_min_base_eur: float | None = None

    def floor_for(self, unit: str) -> float:
        """The materiality floor in the CURRENCY of the base it will be compared with."""
        if unit == "k$":
            return self.rank_min_base
        if unit == "k€" and self.rank_min_base_eur is not None:
            return self.rank_min_base_eur
        raise ValueError(
            f"sin umbral de materialidad para una base en {unit!r}: no se compara con otra moneda"
        )


def load_params() -> Params:
    from app.config_store import effective as CS

    return Params(
        CS.param("rank_min_base"),
        CS.param("gilc_max_abs"),
        CS.param("gilc_min_py"),
        CS.param("rank_min_base_eur"),
    )


# ---------------------------------------------------------------- cells (significance, step 2)
def _unit_of(col: str) -> str:
    """Currency of a base column. An unknown column raises: a silent «k$» would mix currencies (K-060)."""
    try:
        return COLUMN_CURRENCY[col]
    except KeyError:
        raise ValueError(f"columna sin moneda conocida: {col!r}") from None


def make_cell(
    m: ResolvedMeasure, value: float | None, ns_flag: bool, sums: dict[str, float | None], p: Params
) -> Cell:
    """Engine value + the significance rules that are about the measure itself (GILC base, plan 0, #DIV/0!)."""
    if value is None:
        nones = [c for c in m.leaves if sums.get(c, 0.0) is None]
        if nones:
            return Cell(None, True, f"sin dato en Book1 ({', '.join(nones)})")
        return Cell(None, True, "no definido (división por cero)")
    if m.gilc_py:
        py = sums.get(m.gilc_py)
        if py is None:  # a missing PY is «no definido», never a base of 0 k€
            return Cell(value, True, f"base PY ({m.gilc_py}) no definida")
        if py < p.gilc_min_py:
            return Cell(
                value,
                True,
                f"base PY {fmt_num(py, 2)} {_unit_of(m.gilc_py)} < {fmt_num(p.gilc_min_py, 2)} {_unit_of(m.gilc_py)}",
            )
        if abs(value) > p.gilc_max_abs:
            return Cell(value, True, f"GILC fuera de rango (|GILC| > {fmt_num(p.gilc_max_abs * 100, 0)} %)")
    if ns_flag:
        if m.spec.vs is not None and m.spec.vs.base == "plan":
            return Cell(value, True, "plan 0: sin %")
        if m.spec.vs is not None:
            return Cell(value, True, "base del año anterior 0: sin %")
        return Cell(value, True, "denominador 0")
    return Cell(value)


def base_gate(
    m: ResolvedMeasure, sums: dict[str, float | None], p: Params, cat: Catalog
) -> tuple[str, str, float] | None:
    """(reason, unit, floor) when a ratio is n/s because a denominator is below the materiality floor OF ITS CURRENCY
    (applies only when ordering/filtering). The unit of a base is the catalog's; an unknown one raises, never «k$».
    An undefined base is «no definida», never read as 0."""
    for col in m.bases:
        unit = cat.units[col]
        floor = p.floor_for(unit)
        raw = sums.get(col, 0.0)
        if raw is None:
            return f"base {col} no definida", unit, floor
        v = abs(raw)
        if v < floor:
            return f"base {col} {fmt_num(v, 2)} {unit} < {fmt_num(floor, 2)} {unit}", unit, floor
    return None


# ---------------------------------------------------------------- condition (step 3)
def hidden_by_default_cut(total: int, default: int) -> bool:
    """The default top-N cut is worth making only when it hides more than ONE row: «Muestro 5 de 6, el resto suma X» saves nothing and
    loses a name (golden G25)."""
    return total > default + 1


def _meets(op: str, v: float, t: float) -> bool:
    if op == "==":
        return abs(v - t) < ZERO_BAND
    if op == "!=":
        return abs(v - t) >= ZERO_BAND
    return {"<": v < t, "<=": v <= t, ">": v > t, ">=": v >= t}[op]


def _is_sign_test(c, m: ResolvedMeasure) -> bool:
    """A strict sign test of an AMOUNT or a PERCENTAGE («está en negativo / positivo»: `< 0` / `> 0` over k$, k€, a % or pp,
    level or deviation): what shows as 0,00 is zero (ISSUE-064 amounts, ISSUE-076 percentages)."""
    t = c.threshold.value if c.threshold.value is not None else 0.0
    return t == 0.0 and c.cmp in ("<", ">") and m.unit in ("k$", "k€", "ratio", "pp")


def _zero_band(m: ResolvedMeasure) -> float:
    return zero_band(m.unit, m.display_unit)


def _zero_display_rows(cond, rows: list[ResultRow], cs: CompiledStep) -> int:
    """Rows a sign test of the condition leaves out ONLY because the amount rounds to 0,00 on screen (ISSUE-064): the answer
    says how many, so «12 de 39» never hides the client that shows «0,00»."""
    leaves: list[ResolvedMeasure] = []

    def walk(x) -> None:
        if isinstance(x, Cmp):
            m = next((y for y in cs.measures if y.spec == x.measure), None)
            if m is not None and _is_sign_test(x, m):
                leaves.append(m)
        elif isinstance(x, (And, Or)):
            for a in x.args:
                walk(a)
        elif isinstance(x, Not):
            walk(x.arg)

    walk(cond)

    def dust(r: ResultRow) -> bool:
        return any(
            r.cells[m.id].usable and r.cells[m.id].value not in (None, 0) and abs(r.cells[m.id].value) < _zero_band(m)  # type: ignore[arg-type]
            for m in leaves
        )

    return sum(1 for r in rows if dust(r))


def eval_cond(c, row: ResultRow, cs: CompiledStep, member: Callable[[ResultRow], bool]) -> bool | None:
    """Three-valued: None = a ratio the condition needs is n/s on this row. A row passes only on True."""
    if isinstance(c, Cmp):
        m = next(x for x in cs.measures if x.spec == c.measure)
        cell = row.cells[m.id]
        if not cell.usable:
            return None
        t = c.threshold.value if c.threshold.value is not None else 0.0
        v = cell.value
        assert v is not None
        # a «below X» amount at 0,00 has no activity (the long tail has activity); «positive» is just > 0
        if m.unit in ("k$", "k€") and m.spec.vs is None and "B/(W)" not in m.target and c.cmp in ("<", "<="):
            if abs(v) < ZERO_BAND:
                return False
        if _is_sign_test(c, m) and abs(v) < _zero_band(m):
            v = 0.0  # ISSUE-064/076: a figure shown as «0,00» (amount or %) is zero, not negative / positive: the sign agrees with the screen
        return _meets(c.cmp, v, t)
    if isinstance(c, And):
        rs = [eval_cond(a, row, cs, member) for a in c.args]
        return False if any(r is False for r in rs) else None if any(r is None for r in rs) else True
    if isinstance(c, Or):
        rs = [eval_cond(a, row, cs, member) for a in c.args]
        return True if any(r is True for r in rs) else None if any(r is None for r in rs) else False
    if isinstance(c, Not):
        r = eval_cond(c.arg, row, cs, member)
        return None if r is None else not r
    if isinstance(c, InRef):
        return member(row)
    raise TypeError(type(c))


# ---------------------------------------------------------------- ordering (step 5)
def _is_deviation(m: ResolvedMeasure) -> bool:
    return m.spec.vs is not None or "B/(W)" in m.target


def default_order(cs: CompiledStep) -> tuple[str | None, str]:
    """(measure id | 'label', dir) of the step when it declares none: first shown measure, worst first for a
    variation and biggest first for a level (design §6.3 and v2 `is_deviation`)."""
    if cs.step.output == "conteo":
        cands = [m for m in cs.measures if m.unit in ("k$", "k€") and not _is_deviation(m)]
        if cands:
            return cands[0].id, "desc"
    if cs.shown:
        m = next(x for x in cs.measures if x.id == cs.shown[0])
        return m.id, "asc" if _is_deviation(m) else "desc"
    if cs.measures:
        m = cs.measures[0]
        return m.id, "asc" if _is_deviation(m) else "desc"
    return None, "asc"


def _sort(rows: list[ResultRow], by: str | None, direction: str) -> list[ResultRow]:
    def tie(r: ResultRow):
        return (r.label.casefold(), r.first_row)

    if by in (None, "first_appearance"):
        return sorted(rows, key=lambda r: (r.first_row, r.label.casefold()))
    if by == "label":
        return sorted(rows, key=tie, reverse=direction == "desc")

    def key(r: ResultRow):
        cell = r.cells[by]
        if not cell.usable:
            return (1, 0.0, *tie(r))  # n/s and undefined last
        v = cell.value or 0.0
        sv = -abs(v) if direction == "abs" else v if direction == "asc" else -v
        return (0, sv, *tie(r))

    return sorted(rows, key=key)


# ---------------------------------------------------------------- the pipeline of post-ops
@dataclass
class PostResult:
    universe: list[ResultRow]
    matched: list[ResultRow]
    shown: list[ResultRow]
    exclusions: list[Exclusion] = field(default_factory=list)
    excluded_ns: int = 0
    order_id: str | None = None
    order_dir: str | None = None
    limit: int | None = None
    zero_display: int = 0  # rows a sign test left out because their amount shows as 0,00 (ISSUE-064)


def _tri(v: str, default: bool) -> bool:
    return default if v == "default" else v == "yes"


def _aggregate_excluded(
    rows: list[ResultRow], cs: CompiledStep, cat: Catalog, p: Params
) -> tuple[dict[str, Cell], dict[str, float]]:
    """Evaluate every measure on the COMBINED sums of the excluded rows (K-013): exact, not a sum of ratios."""
    sums: dict[str, float | None] = {}
    for r in rows:
        for k, v in r.sums.items():
            sums[k] = sums.get(k, 0.0) + v
    run = evaluator(cat)
    out = {}
    for m in cs.measures:
        v, ns = run(m, sums)
        out[m.id] = make_cell(m, v, ns, sums, p)
    return out, sums


def apply(
    cs: CompiledStep,
    rows: list[ResultRow],
    cat: Catalog,
    p: Params,
    member: Callable[[ResultRow], bool] | None = None,
) -> PostResult:
    step = cs.step
    exclusions: list[Exclusion] = []
    live = [r for r in rows if r.in_primary]

    # ---- materiality (step 4) first as far as WHICH rows exist: small accounts / unassigned / population / extras
    if (
        step.output in ANALYTIC
    ):  # a bridge / contribution needs EVERY node: the constructor orders and cuts by contribution
        universe = _sort(list(live), "label", "asc")
        return PostResult(universe, universe, universe, [], 0, "label", "asc", None)
    mat = step.materiality
    first = cs.axes[0] if cs.axes else None
    if step.output in ("ranking", "conteo") and first is not None:
        drop: list[ResultRow] = []
        keep: list[ResultRow] = []
        client = first.kind == "dim" and first.name == CLIENT_DIM
        if step.output == "ranking":
            on = _tri(mat.exclude_not_assigned, True) if client else _tri(mat.exclude_small_accounts, True)
        else:
            on = client  # a count of CLIENTS: the no-client bucket «0» is not one (ISSUE-065, «4 de 15» had 14 in /api/missing-rev)
        pop_vals = _population_exclusions(cs, cat) if step.output == "conteo" else set()
        for r in live:
            lab = r.key[0] if r.key else None
            folded = None if lab is None else str(lab).casefold()
            if first.kind == "block" and r.extra:  # a count of blocks never counts «Fuera de portfolio» (hold-out COUNT)
                drop.append(r)
            elif first.kind == "dim" and on and is_unmapped(lab):
                drop.append(r)
            elif first.kind == "dim" and folded in pop_vals:
                drop.append(r)
            else:
                keep.append(r)
        if drop:
            kind = (
                "extra_member" if first.kind == "block"
                else "population" if step.output == "conteo"
                else "not_assigned" if client else "small_accounts"
            )  # fmt: skip
            cells, _ = _aggregate_excluded(drop, cs, cat, p)
            reason = {
                "not_assigned": "el cliente «Not Assigned» (filas sin cliente asignado)",
                "small_accounts": f"la cartera de pequeñas cuentas ({first.name} «0»)",
                "population": (
                    "la cartera sin cliente («0») y «Not Assigned», que no son clientes" if client
                    else "los grupos fuera de la población"
                ),
                "extra_member": "«Fuera de portfolio» (Sub-Ind sin responsable)",
            }[kind]
            exclusions.append(Exclusion(kind, reason, len(drop), tuple(r.label for r in drop), cells))
        live = keep

    # ---- significance of the ratios the step orders / filters by (step 2): the materiality floor
    by_measure: list[MeasureSpec] = []
    if isinstance(step.order, Order) and isinstance(step.order.by, MeasureSpec):
        by_measure.append(step.order.by)
    from app.agents.consulta.v4.compile.compiler import _cond_measures  # noqa: PLC0415

    by_measure += _cond_measures(step.condition)
    gated: list[ResolvedMeasure] = []
    if mat.min_base == "default" and step.output in ("ranking", "conteo", "composicion"):
        for spec in by_measure:
            m = next(x for x in cs.measures if x.spec == spec)
            if m.is_ratio and m not in gated:
                gated.append(m)
    base_hit: dict[int, tuple[str, str, float]] = {}
    for r in live:
        for m in gated:
            hit = base_gate(m, r.sums, p, cat)
            if hit and r.cells[m.id].value is not None and not r.cells[m.id].ns:
                r.cells[m.id] = Cell(r.cells[m.id].value, True, hit[0])
                base_hit.setdefault(id(r), hit)

    universe = list(live)

    # ---- condition (step 3)
    ns_dropped: list[ResultRow] = []
    if step.condition is not None:
        mem = member or (lambda _r: False)
        matched = []
        for r in universe:
            res = eval_cond(step.condition, r, cs, mem)
            if res is True:
                matched.append(r)
            elif res is None:
                ns_dropped.append(r)
        if step.output in ("conteo", "ranking") and ns_dropped:  # «N de M»: M counts the groups the condition could be tested on (ISSUE-065)
            gone = {id(r) for r in ns_dropped}
            universe = [r for r in universe if id(r) not in gone]
    else:
        matched = list(universe)

    # ---- ordered by a ratio that is n/s: not ranked (with its reason)
    by_id, direction = (None, "asc")
    if isinstance(step.order, Order):
        if isinstance(step.order.by, MeasureSpec):
            by_id = next(x for x in cs.measures if x.spec == step.order.by).id
        else:
            by_id = step.order.by
        direction = step.order.dir
    elif any(a.kind == "member" for a in cs.axes) and step.output != "ranking":
        by_id = "first_appearance"
    elif step.output == "composicion":
        by_id, direction = default_order(cs)
    else:
        by_id, direction = default_order(cs)
    if by_id not in (None, "label", "first_appearance") and gated:
        n_before = len(matched)
        dropped_here = [r for r in matched if not r.cells[by_id].usable and any(m.id == by_id for m in gated)]
        if dropped_here:
            matched = [r for r in matched if r not in dropped_here]
            ns_dropped += dropped_here
        assert n_before >= len(matched)

    if ns_dropped:
        base_rows = [r for r in ns_dropped if id(r) in base_hit]
        other = [r for r in ns_dropped if id(r) not in base_hit]
        for kind, grp, why in (
            ("base", base_rows, "base (denominador) inferior al umbral de materialidad"),
            ("ns", other, "valor no significativo (n/s)"),
        ):
            if grp:
                cells, _ = _aggregate_excluded(grp, cs, cat, p)
                _w, unit, floor = base_hit[id(grp[0])] if kind == "base" else ("", "k$", None)
                if kind == "base":
                    why = f"base (denominador) inferior a {fmt_num(floor, 2)} {unit}"
                exclusions.append(
                    Exclusion(kind, why, len(grp), tuple(r.label for r in grp), cells, floor, unit)
                )  # fmt: skip

    matched = _sort(matched, by_id, direction)
    universe = _sort(universe, by_id, direction)

    # ---- limit (step 6): the user's number, else the policy default; never silent (totals are kept)
    limit = step.limit
    if limit is None:
        if step.output == "ranking":
            # CL-6: a condition with no top-N asked lists EVERY member that meets it (policy/rules.py is the one source)
            limit = (
                LIST_CAP
                if cl6_complete(has_condition=step.condition is not None, asked_top_n=False)
                or not hidden_by_default_cut(len(matched), DEFAULT_RANK_N)
                else DEFAULT_RANK_N
            )
        elif step.output == "conteo":
            limit = LIST_CAP
        elif step.output == "valor" and cs.axes:
            limit = DETAIL_MAX
    shown = matched[:limit] if limit is not None else list(matched)
    return PostResult(
        universe,
        matched,
        shown,
        exclusions,
        len(ns_dropped),
        by_id if by_id not in (None,) else None,
        direction,
        limit,
        _zero_display_rows(step.condition, universe, cs) if step.condition is not None else 0,
    )


def _population_exclusions(cs: CompiledStep, cat: Catalog) -> set[str]:
    """Folded labels the population's `exclude` sets name on the axis dimension (clientes: Not Assigned)."""
    first = cs.axes[0]
    out: set[str] = set()
    for pop in cat.sections.populations.values():
        if pop.axis and pop.axis.get("kind") == first.kind and pop.axis.get("name") == first.name:
            for sname in pop.exclude:
                info = cat.named_set(sname)
                if info and info.dim == first.name:
                    out |= {v.casefold() for v in info.values}
            break
    return out
