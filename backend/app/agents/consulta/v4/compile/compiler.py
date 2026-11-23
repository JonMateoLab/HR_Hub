"""BoundQuery -> ExecPlan (design §5.1).

Per step: measures -> executable targets and base columns by row type; perimeter -> signed normal form; axes ->
group dimensions; then one `AggregateRequest` per (term x row-type family) (x side for `comparar`), deduplicated by
hash. The semantic compiler (ADR-0024) is not touched: it stays the only place with the compile-time guardrails, and
a `SemanticError` it raises at run time is the executor's to translate.

Decisions the design leaves open, all local to this file:
  * `match="raw"` for every request (Excel-pivot matching, ADR-0012). v2 asked everything that way and its figures
    reconcile with the PRD; mixing `norm` and `raw` inside one plan would make the same label mean two things.
  * A step is "deferred" when its perimeter holds a `PRef`: the rows it selects exist only after the referenced step
    ran, so its requests are compiled by the executor (`compile_step(..., refs=...)`).
  * The group universe of a step is the group set of its PRIMARY row-type family (`MMB` when any measure reads P&L):
    a client with only Missing Rev rows is no "client with 0 Revenue" (v2 S086). Groups seen only in another family
    still count in the totals (so totals stay exact) but are flagged and never listed.
  * A block axis (`responsable_block`) is computed by asking for Sub-Ind and folding it to the block, not by one
    request per member: the blocks partition Sub-Ind, so the sums are identical and the request count stays low.

TRACE: docs/design/18-CONSULTA-V3-DESIGN.md §5.1, §5.2; K-058, K-059, K-060, ADR-0012, ADR-0024
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field

from app.agents.consulta.v4.compile.errors import CompileError
from app.agents.consulta.v4.compile.measures import ResolvedMeasure, resolve_measure
from app.agents.consulta.v4.compile.perimeter import (
    NF,
    OUT_OF_PORTFOLIO,
    SUB_IND,
    RefResolver,
    normal_form,
    perimeter_text,
)
from app.agents.consulta.v4.qpl.catalog import Catalog
from app.agents.consulta.v4.qpl.describe import axis_text
from app.agents.consulta.v4.qpl.schema import (
    And,
    Axis,
    Cmp,
    Cond,
    InRef,
    MeasureSpec,
    Not,
    Or,
    Order,
    Perimeter,
    PIntersect,
    PNot,
    PRef,
    PUnion,
    Query,
    ResultRef,
    Step,
    Vs,
)
from app.semantic.request import AggregateRequest, DimFilter

MAX_REQUESTS = 24  # QV-25
CLIENT_DIM = "Master Client Level 1 Name"
DEFAULT_DIM = "Sub-CG"
DATA_OUTPUTS = ("valor", "ranking", "conteo", "composicion", "puente", "drivers", "contribucion", "comparar")
PRIMARY_ROW_TYPE = "MMB"  # P&L rows: the universe of clients / groups of the close
BRIDGE_BASES = ("Revenue", "Sales", "Contract CI")
ANALYTIC_OUTPUTS = ("puente", "drivers", "contribucion")
# The extra cells a `drivers` answer reads next to the measure asked (design §5.4, `_causas`): volume (Revenue), margin
# (CCI%, Contract CI), Sales / B2B and Missing Rev, each against plan. The compiler adds them to the step as computed
# measures that are never shown, so every figure of the answer is an engine cell with its formula and provenance.
_VS = lambda key, form: MeasureSpec(key=key, vs=Vs(base="plan", form=form))  # noqa: E731
DRIVER_SPECS: tuple[MeasureSpec, ...] = (
    MeasureSpec(key="Revenue"), MeasureSpec(key="Revenue Plan"), _VS("Revenue", "abs"), _VS("Revenue", "pct"),
    MeasureSpec(key="Contract CI"), MeasureSpec(key="Contract CI Plan"), _VS("Contract CI", "abs"),
    MeasureSpec(key="CCI%"), MeasureSpec(key="CCI% Plan"), _VS("CCI%", "pp"),
    MeasureSpec(key="Sales"), MeasureSpec(key="Sales Plan"), _VS("Sales", "abs"),
    MeasureSpec(key="B2B"), MeasureSpec(key="B2B Plan"), MeasureSpec(key="Missing Revenues"),
)  # fmt: skip


@dataclass(frozen=True)
class RequestSpec:
    """One aggregate request and how its rows enter the step: `sign` x rows, for `side`, in row-type `family`."""

    hash: str
    request: AggregateRequest
    family: str
    side: int = 0
    term: int = 0
    sign: int = 1

    @property
    def cache_key(self) -> str:
        return self.hash


@dataclass(frozen=True)
class AxisPlan:
    """A component of the row key. dim: a Book1 dimension; block: folded from Sub-Ind; member: a measure-axis column."""

    kind: str  # dim | block | member
    name: str
    label: str
    members: tuple[str, ...] = ()  # block: codes; member: labels
    targets: tuple[tuple[str, str], ...] = ()  # member: (label, measure target)
    hidden: bool = False  # requested only to fold a block, not a visible key part


@dataclass(frozen=True)
class SideSpec:
    perimeter: Perimeter
    nf: NF
    text: str


@dataclass(frozen=True)
class CompiledStep:
    step: Step
    measures: tuple[ResolvedMeasure, ...]  # everything computed: shown first, then condition/order extras
    shown: tuple[str, ...]  # ids of `step.measures`, in order
    nf: NF = ()
    perimeter_text: str = ""
    sides: tuple[SideSpec, ...] = ()
    axes: tuple[AxisPlan, ...] = ()
    request_dims: tuple[str, ...] = ()  # group_by sent to the repository
    primary_family: str = PRIMARY_ROW_TYPE
    extra_columns: tuple[str, ...] = ()  # base columns a constructor needs beyond the measures' leaves
    requests: tuple[RequestSpec, ...] = ()
    depends_on: tuple[str, ...] = ()  # step ids of this turn this one reads
    deferred: bool = False

    def measure(self, spec: MeasureSpec) -> ResolvedMeasure:
        for m in self.measures:
            if m.spec == spec:
                return m
        raise KeyError(spec)

    @property
    def step_id(self) -> str:
        return self.step.id


@dataclass(frozen=True)
class ExecPlan:
    query: Query
    steps: tuple[CompiledStep, ...]
    catalog: Catalog = field(repr=False, compare=False, default=None)  # type: ignore[assignment]

    def step(self, sid: str) -> CompiledStep:
        return next(s for s in self.steps if s.step_id == sid)

    @property
    def shown(self) -> tuple[str, ...]:
        return self.query.show or (self.query.steps[-1].id,)

    @property
    def n_requests(self) -> int:
        return sum(len(s.requests) for s in self.steps)


# ---------------------------------------------------------------- walkers
def _cond_measures(c: Cond | None) -> list[MeasureSpec]:
    if c is None:
        return []
    if isinstance(c, Cmp):
        return [c.measure]
    if isinstance(c, (And, Or)):
        return [m for a in c.args for m in _cond_measures(a)]
    if isinstance(c, Not):
        return _cond_measures(c.arg)
    return []


def _cond_refs(c: Cond | None) -> list[ResultRef]:
    if c is None:
        return []
    if isinstance(c, InRef):
        return [c.ref]
    if isinstance(c, (And, Or)):
        return [r for a in c.args for r in _cond_refs(a)]
    if isinstance(c, Not):
        return _cond_refs(c.arg)
    return []


def _perimeter_refs(p: Perimeter) -> list[ResultRef]:
    if isinstance(p, PRef):
        return [p.ref]
    if isinstance(p, (PIntersect, PUnion)):
        return [r for a in p.args for r in _perimeter_refs(a)]
    if isinstance(p, PNot):
        return _perimeter_refs(p.arg) + _perimeter_refs(p.within)
    return []


def step_refs(step: Step) -> tuple[list[ResultRef], list[ResultRef]]:
    """(references in the perimeter(s) - need the rows to compile, references in the condition - need them to run)."""
    per = _perimeter_refs(step.perimeter)
    if step.sides:
        for s in step.sides.perimeters:
            per += _perimeter_refs(s)
    return per, _cond_refs(step.condition)


def referenced_steps(step: Step, previous: list[str]) -> tuple[str, ...]:
    out: list[str] = []
    for r in [*step_refs(step)[0], *step_refs(step)[1]]:
        if r.turn == 0:
            sid = previous[-1] if r.step == "last" and previous else r.step
            if sid not in out:
                out.append(sid)
    return tuple(out)


# ---------------------------------------------------------------- helpers
def request_hash(req: AggregateRequest) -> str:
    body = {
        "m": list(req.measures),
        "g": list(req.group_by),
        "f": {k: [list(v.include) if v.include is not None else None, list(v.exclude) if v.exclude else None]
              for k, v in sorted(req.filters.items())},
        "r": list(req.row_types or ()),
        "x": req.match,
    }  # fmt: skip
    return hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def _default_group_dim(step: Step, cat: Catalog) -> str:
    """v2 `default_group_dim`: a perimeter scoped to a Sub-CG / Sub-Ind / block decomposes by client, else by Sub-CG."""

    def scoped(p: Perimeter) -> bool:
        from app.agents.consulta.v4.qpl.schema import PFilter, PSet

        if isinstance(p, PFilter):
            return p.dim in (DEFAULT_DIM, SUB_IND)
        if isinstance(p, PSet):
            info = cat.named_set(p.name)
            return bool(info and (info.members or info.dim in (DEFAULT_DIM, SUB_IND)))
        if isinstance(p, (PIntersect, PUnion)):
            return any(scoped(a) for a in p.args)
        if isinstance(p, PNot):
            return scoped(p.within)
        return False

    return CLIENT_DIM if scoped(step.perimeter) else DEFAULT_DIM


# Dimensions that already narrow the perimeter to one business unit or segment: decomposing by Sub-CG would give 1-2
# groups (measured on Sep FY27: Cluster, MM-Cluster and Segment «Top Client» sit in 1-3 Sub-CG), so a bridge, drivers
# or contribution goes down to the clients. A client pinned by the perimeter has one Sub-CG: it goes by Service Group.
_NARROWING_DIMS = (DEFAULT_DIM, SUB_IND, "Cluster", "MM-Cluster", "Segment")
CLIENT_SPLIT_DIM = "Service Group"
_NARROWING_LENSES = ("top-clients", "mid-market", "clusters")


def _perimeter_dims(p: Perimeter, cat: Catalog) -> tuple[set[str], bool]:
    """(dimensions the perimeter filters on, whether it is a lens / block that scopes to a business unit)."""
    from app.agents.consulta.v4.qpl.schema import PFilter, PLens, PSet

    if isinstance(p, PFilter):
        return {p.dim}, False
    if isinstance(p, PSet):
        info = cat.named_set(p.name)
        return ({info.dim} if info and info.dim else set()), bool(info and info.members)
    if isinstance(p, PLens):
        return set(), p.lens in _NARROWING_LENSES
    if isinstance(p, (PIntersect, PUnion)):
        parts = [_perimeter_dims(a, cat) for a in p.args]
        return set().union(*(d for d, _ in parts)), any(b for _, b in parts)
    if isinstance(p, PNot):
        return _perimeter_dims(p.within, cat)
    return set(), False


def analytic_default_dim(step: Step, cat: Catalog) -> str:
    """Axis of a bridge / drivers / contribution that names none (the state agent leaves it to the compiler).

    The question is «where does the deviation sit?», so the axis must have several groups inside the perimeter:
    Sub-CG for the whole portfolio; the clients when the perimeter is already a Sub-CG / Sub-Ind / block / cluster /
    segment; the Service Group when the perimeter is pinned to clients (one client lives in one Sub-CG).
    """
    dims, scoped = _perimeter_dims(step.perimeter, cat)
    if dims == {CLIENT_DIM}:
        return CLIENT_SPLIT_DIM
    if scoped or any(d in _NARROWING_DIMS for d in dims):
        return CLIENT_DIM
    return DEFAULT_DIM


def _axes(step: Step, cat: Catalog) -> tuple[AxisPlan, ...]:
    raw: list[Axis] = list(step.group_by)
    if step.output == "conteo" and isinstance(step.population, Axis):
        raw = [step.population]
    if step.output in ANALYTIC_OUTPUTS and not raw:
        raw = [Axis(kind="dim", name=analytic_default_dim(step, cat))]
    elif step.output == "ranking" and not raw:
        raw = [Axis(kind="dim", name=_default_group_dim(step, cat))]
    out: list[AxisPlan] = []
    for a in raw:
        if a.kind == "dim":
            if cat.dimension(a.name) is None:
                raise CompileError(
                    "QV-02", f"La dimensión {a.name!r} no existe en el catálogo.", path="group_by"
                )
            out.append(AxisPlan("dim", a.name, a.name))
        elif a.kind == "set":
            info = cat.named_set(a.name)
            if info is None or not info.members:
                raise CompileError("QV-10", f"{a.name!r} no se puede usar como eje.", path="group_by")
            out.append(AxisPlan("block", a.name, axis_text(a, cat), members=info.members))
        else:
            ax = cat.measure_axis(a.name)
            if ax is None:
                raise CompileError("QV-02", f"El eje de medida {a.name!r} no existe.", path="group_by")
            out.append(
                AxisPlan(
                    "member", a.name, ax.label, members=tuple(ax.members), targets=tuple(ax.members.items())
                )
            )
    if sum(1 for a in out if a.kind == "member") > 1:
        raise CompileError("QV-10", "Solo un eje de medida por paso.", path="group_by")
    return tuple(out)


def _bridge_columns(m: ResolvedMeasure, cat: Catalog) -> tuple[str, ...]:
    """Columns a bridge / contribution needs next to the deviation itself: actual and plan of the base."""
    key = m.spec.key
    base = key
    if base in BRIDGE_BASES:
        return (base, f"{base} Plan")
    if key == "CCI%":
        return ("Contract CI", "Revenue", "Contract CI Plan", "Revenue Plan")
    return ()


def ratio_reference_spec(spec: MeasureSpec) -> MeasureSpec | None:
    """The measure that holds the plan / last-year VALUE of a margin shown as a deviation in pp («CCI% vs plan (pp)» -> `CCI% Plan`,
    `CCI% LFY`): decision of the controller 2026-11-05, an answer against the plan or last year always shows the reference value. None for any
    other measure (a base measure's reference is the `{key} Plan` / `{key} Prior Year` column, `outputs.base.reference_column`)."""
    v = spec.vs
    if v is None or v.form != "pp" or v.base not in ("plan", "lfy") or spec.variant == "operations":
        return None
    return MeasureSpec(key=f"{spec.key} {'Plan' if v.base == 'plan' else 'LFY'}") if spec.key == "CCI%" else None


# ---------------------------------------------------------------- step
def compile_step(
    step: Step, cat: Catalog, refs: RefResolver | None = None, *, previous: list[str] | None = None
) -> CompiledStep:
    previous = previous or []
    deps = referenced_steps(step, previous)
    per_refs, _ = step_refs(step)
    if step.time.period != "loaded":
        raise CompileError(
            "QV-17", "Solo existe el cierre cargado: el periodo pedido no tiene fuente.", "sin_fuente(period)"
        )
    if step.output not in DATA_OUTPUTS:
        raise CompileError("CP-01", f"La salida {step.output!r} no se compila a peticiones de datos.")
    if per_refs and refs is None:
        return CompiledStep(step, (), (), depends_on=deps, deferred=True)

    # ---- measures: shown first, then what the condition / order need, then a probe for pure counts
    shown = [resolve_measure(m, cat) for m in step.measures]
    wanted: list[MeasureSpec] = [*_cond_measures(step.condition)]
    if step.order is not None and isinstance(step.order, Order) and isinstance(step.order.by, MeasureSpec):
        wanted.append(step.order.by)
    if step.output == "drivers":
        wanted += list(DRIVER_SPECS)
    if step.output == "valor" and not step.group_by:
        wanted += [r for m in shown if (r := ratio_reference_spec(m.spec)) is not None]  # the plan / last-year margin (ISSUE-158)
    extras = [resolve_measure(s, cat) for s in wanted]
    allm: list[ResolvedMeasure] = []
    for m in [*shown, *extras]:
        if all(m.id != x.id for x in allm):
            allm.append(m)
    if not allm:
        allm.append(resolve_measure(MeasureSpec(key="Revenue"), cat))  # probe: gives the groups of a count
        shown = []

    axes = _axes(step, cat)
    if step.output == "conteo" and step.population == "rows":
        # counting ROWS of Book1 has no group axis and no per-row condition: the answer is two counts of one row type
        if axes or step.condition is not None:
            raise CompileError(
                "QV-13",
                "Contar filas no admite ejes de agrupación ni condición: cuenta las filas del perímetro.",
            )
        if not shown:
            raise CompileError("QV-13", "Contar filas exige una medida que fije el tipo de fila.")
    request_dims: list[str] = []
    for a in axes:
        if a.kind == "dim" and a.name not in request_dims:
            request_dims.append(a.name)
    if any(a.kind == "block" for a in axes) and SUB_IND not in request_dims:
        request_dims.append(SUB_IND)
    if len(request_dims) > 2 + (1 if any(a.kind == "block" for a in axes) else 0):
        raise CompileError("QV-10", "Como mucho 2 ejes de agrupación.", path="group_by")

    # ---- member-axis targets are measures too (their columns must be requested)
    member_ms = [
        resolve_measure(MeasureSpec(key=t), cat) for a in axes if a.kind == "member" for _, t in a.targets
    ]
    extra_cols: list[str] = []
    if step.output in ("puente", "contribucion", "drivers") and shown:
        extra_cols = list(_bridge_columns(shown[0], cat))
    elif step.output in ("valor", "ranking", "comparar") and shown:
        # an answer against the plan or last year shows that VALUE next to actual and deviation (decision of the controller 2026-11-05): the
        # reference column, and the actual when the deviation is shown alone (a list ranked by it), so every figure is an engine sum
        for m in shown:
            if m.spec.vs is not None and m.spec.key in BRIDGE_BASES and m.spec.variant != "operations" and m.spec.vs.form in ("abs", "pct"):
                col = f"{m.spec.key} Plan" if m.spec.vs.base == "plan" else f"{m.spec.key} Prior Year"
                if col not in cat.row_types:
                    continue
                for c in ((m.spec.key, col) if axes or step.output == "comparar" else (col,)):
                    if c in cat.row_types and c not in extra_cols:
                        extra_cols.append(c)

    # ---- columns per row-type family
    fam_cols: dict[str, list[str]] = {}
    for m in [*allm, *member_ms]:
        for rt, cols in m.families:
            for c in cols:
                if c not in fam_cols.setdefault(rt, []):
                    fam_cols[rt].append(c)
    for c in extra_cols:
        rts = sorted(cat.row_types.get(c, frozenset()))
        if len(rts) != 1:
            raise CompileError("QV-02", f"La columna {c!r} no tiene un tipo de fila único.")
        if c not in fam_cols.setdefault(rts[0], []):
            fam_cols[rts[0]].append(c)
    primary = PRIMARY_ROW_TYPE if PRIMARY_ROW_TYPE in fam_cols else sorted(fam_cols)[0]

    # ---- perimeters -> normal form -> requests
    if step.output == "comparar":
        if step.sides is None:
            raise CompileError("QV-14", "comparar necesita sides.")
        sides = tuple(
            SideSpec(p, normal_form(p, cat, refs), perimeter_text(p, cat)) for p in step.sides.perimeters
        )
        nf: NF = ()
        text = " frente a ".join(s.text for s in sides)
    else:
        sides = ()
        nf = normal_form(step.perimeter, cat, refs)
        text = perimeter_text(step.perimeter, cat)
    specs: dict[str, RequestSpec] = {}
    plans = [(i, s.nf) for i, s in enumerate(sides)] if sides else [(0, nf)]
    out_req: list[RequestSpec] = []
    for side, terms in plans:
        for ti, term in enumerate(terms):
            filters = {d: DimFilter(inc, exc) for d, (inc, exc) in term.filters().items()}
            for fam, cols in sorted(fam_cols.items()):
                req = AggregateRequest(
                    measures=tuple(sorted(cols)),
                    group_by=tuple(request_dims) if not sides else (),
                    filters=filters,
                    row_types=(fam,),
                    match="raw",
                )
                h = request_hash(req)
                out_req.append(RequestSpec(h, req, fam, side, ti, term.sign))
                specs.setdefault(h, out_req[-1])
    if len(specs) > MAX_REQUESTS:
        raise CompileError(
            "QV-25",
            f"Se necesitan {len(specs)} peticiones (máximo {MAX_REQUESTS}).",
            "aclarar(output): parte la pregunta",
        )
    return CompiledStep(
        step=step,
        measures=tuple(allm),
        shown=tuple(m.id for m in shown),
        nf=nf,
        perimeter_text=text,
        sides=sides,
        axes=axes,
        request_dims=tuple(request_dims),
        primary_family=primary,
        extra_columns=tuple(extra_cols),
        requests=tuple(out_req),
        depends_on=deps,
    )


def compile_query(query: Query, cat: Catalog) -> ExecPlan:
    steps: list[CompiledStep] = []
    prev: list[str] = []
    for s in query.steps:
        steps.append(compile_step(s, cat, None, previous=list(prev)))
        prev.append(s.id)
    return ExecPlan(query, tuple(steps), cat)


__all__ = [
    "AxisPlan", "CompileError", "CompiledStep", "ExecPlan", "MAX_REQUESTS", "OUT_OF_PORTFOLIO", "RequestSpec",
    "SideSpec", "compile_query", "compile_step", "request_hash", "step_refs",
]  # fmt: skip
