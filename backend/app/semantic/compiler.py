"""Semantic request -> guardrail-checked :class:`Resolved` -> parameterised SQL.

``resolve()`` is the single place where guardrails live; both the SQL compiler (this module) and the
pandas executor (``repo/frame.py``) consume its output, so Sqlite and Parquet repositories cannot
diverge on what is allowed.

Guardrails (all at compile time):
  unknown dim/measure -> error; non-additive / source-less / unit-unknown measure -> refused;
  non-groupable dim (row type "B") -> refused; k$ with k€ (or unknown unit) in one sum_of -> refused;
  derived measures (B/(W) Plan..) never summed with others (K-050); measures of different row types
  never combined (K-060); each measure only reads rows of its own row type(s) (P&L from MMB, CTD/EAC
  from EAC, Missing Rev from "Missing Revenues"); MM-Cluster only with Segment = MM-PRD (K-059);
  values only ever travel as bound parameters, identifiers only from the slug whitelist.

SQL is dialect-neutral (double-quoted identifiers, CASE/COALESCE/SUM/MIN/COUNT, ROW_NUMBER window,
LIMIT ? OFFSET ?), paramstyle ``qmark`` (SQLite) or ``format`` (psycopg: ``%s``).

TRACE: ADR-0024; semantic_layer.yaml; K-013, K-030, K-050, K-054..K-056, K-059, K-060
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from app.semantic.errors import (
    BadRequest,
    MeasureRefused,
    RequiresFilter,
    RowTypeViolation,
    UnitMix,
    UnknownDimension,
    UnknownMeasure,
)
from app.semantic.layer import CK_SUFFIX, RAW_SUFFIX, Dimension, Measure, SemanticLayer, load_layer
from app.semantic.request import MAX_LIMIT, MAX_PAGE_SIZE, AggregateRequest, Label, SumOf, coerce_request

MAX_FILTER_VALUES = 20_000
ParamStyle = Literal["qmark", "format"]


@dataclass(frozen=True)
class OutMeasure:
    alias: str
    parts: tuple[Measure, ...]
    unit: str
    row_types: tuple[str, ...] | None


@dataclass(frozen=True)
class ResolvedFilter:
    dim: Dimension
    include: tuple[Label, ...] | None  # case-folded when match == "raw"
    exclude: tuple[Label, ...] | None


@dataclass(frozen=True)
class Resolved:
    request: AggregateRequest
    group: tuple[Dimension, ...]
    measures: tuple[OutMeasure, ...]
    filters: tuple[ResolvedFilter, ...]
    row_types: tuple[str, ...] | None
    match: str

    @property
    def units(self) -> dict[str, str]:
        return {m.alias: m.unit for m in self.measures}


@dataclass(frozen=True)
class Compiled:
    sql: str
    params: tuple[Any, ...]


def fold(v: Label, match: str) -> Label:
    return v if v is None or match != "raw" else v.casefold()


# ---------------------------------------------------------------- guardrails
def _dim(layer: SemanticLayer, name: str) -> Dimension:
    d = layer.dimensions.get(name)
    if d is None:
        raise UnknownDimension(f"unknown dimension {name!r}")
    return d


def _measure(layer: SemanticLayer, name: str) -> Measure:
    m = layer.measures.get(name)
    if m is None:
        raise UnknownMeasure(f"unknown measure {name!r}")
    if not m.queryable or not m.additive:
        why = m.refuse_reason or "measure is not additive / has no documented source"
        raise MeasureRefused(f"measure {name!r} cannot be summed: {why}")
    return m


def _out_measure(layer: SemanticLayer, spec: str | SumOf) -> OutMeasure:
    if isinstance(spec, str):
        m = _measure(layer, spec)
        return OutMeasure(spec, (m,), m.unit, m.row_types)
    names = spec.measures
    if len(names) < 2 or len(set(names)) != len(names):
        raise BadRequest("sum_of needs two or more distinct measures")
    if not spec.as_ or spec.as_ in layer.slugs:
        raise BadRequest(f"sum_of alias {spec.as_!r} is empty or collides with a Book1 column")
    parts = tuple(_measure(layer, n) for n in names)
    units = {p.unit for p in parts}
    if len(units) != 1 or "unknown" in units:
        raise UnitMix(f"cannot combine units {sorted(units)} in one expression (k$ and k€ never mix, K-030)")
    derived = [p.name for p in parts if p.derived_from]
    if derived:
        raise MeasureRefused(f"derived measures are never summed with others (K-050): {derived}")
    rts = {p.row_types for p in parts}
    if len(rts) != 1:
        raise RowTypeViolation("measures of different row types are never combined (K-060)")
    return OutMeasure(spec.as_, parts, parts[0].unit, parts[0].row_types)


def _check_requires(
    layer: SemanticLayer, used: set[str], filters: tuple[ResolvedFilter, ...], match: str
) -> None:
    by_dim = {f.dim.name: f for f in filters}
    for name in sorted(used):
        for need_dim, need_val in layer.dimensions[name].requires_filter.items():
            f = by_dim.get(need_dim)
            ok = (
                f is not None
                and f.include
                and all(v is not None and v.casefold() == need_val.casefold() for v in f.include)
            )
            if not ok:
                raise RequiresFilter(f"{name!r} only makes sense with {need_dim} = {need_val!r} (K-059)")


def resolve(
    request: AggregateRequest | dict[str, Any],
    layer: SemanticLayer | None = None,
    *,
    allow_no_measures: bool = False,
) -> Resolved:
    layer = layer or load_layer()
    req = coerce_request(request)
    if req.match not in ("norm", "raw"):
        raise BadRequest("match must be 'norm' or 'raw'")
    if not req.measures and not allow_no_measures:
        raise BadRequest("at least one measure is required")
    if len(set(req.group_by)) != len(req.group_by):
        raise BadRequest("duplicate group_by dimension")
    group = []
    for g in req.group_by:
        d = _dim(layer, g)
        if not d.groupable:
            raise BadRequest(f"dimension {g!r} cannot be grouped by (row type: it separates measures, K-060)")
        group.append(d)
    measures = tuple(_out_measure(layer, m) for m in req.measures)
    aliases = [m.alias for m in measures]
    if len(set(aliases)) != len(aliases):
        raise BadRequest("duplicate measure alias")
    clash = set(aliases) & set(req.group_by)
    if clash:
        raise BadRequest(f"alias collides with a group_by dimension: {sorted(clash)}")
    flt: list[ResolvedFilter] = []
    for name, f in req.filters.items():
        d = _dim(layer, name)
        for lst in (f.include, f.exclude):
            if lst is not None and len(lst) > MAX_FILTER_VALUES:
                raise BadRequest(f"too many filter values for {name!r}")
        inc = None if f.include is None else tuple(fold(v, req.match) for v in f.include)
        exc = None if f.exclude is None else tuple(fold(v, req.match) for v in f.exclude)
        flt.append(ResolvedFilter(d, inc, exc))
    filters = tuple(flt)
    row_types = req.row_types
    if row_types is not None:
        bad = [t for t in row_types if t not in layer.row_types]
        if bad:
            raise RowTypeViolation(f"unknown row type(s) {bad}; known: {sorted(layer.row_types)}")
        for m in measures:
            if m.row_types is not None and not set(m.row_types) & set(row_types):
                raise RowTypeViolation(
                    f"measure {m.alias!r} lives in row type {list(m.row_types)}, not {list(row_types)}"
                )
    used = {d.name for d in group} | {f.dim.name for f in filters}
    _check_requires(layer, used, filters, req.match)
    valid_order = set(aliases) | set(req.group_by) | {"_first_row"}
    for o in req.order_by:
        if o.by not in valid_order or o.direction not in ("asc", "desc"):
            raise BadRequest(f"bad order_by {o.by!r}")
    if req.limit is not None and not 0 < req.limit <= MAX_LIMIT:
        raise BadRequest(f"limit must be in 1..{MAX_LIMIT}")
    return Resolved(req, tuple(group), measures, filters, row_types, req.match)


# ---------------------------------------------------------------- SQL
class _Sql:
    """Accumulates SQL text and bound params in textual order."""

    def __init__(self, style: ParamStyle):
        self.ph = "?" if style == "qmark" else "%s"
        self.params: list[Any] = []

    def bind(self, value: Any) -> str:
        self.params.append(value)
        return self.ph

    def binds(self, values: list[Any] | tuple[Any, ...]) -> str:
        return ", ".join(self.bind(v) for v in values)


def q(identifier: str) -> str:
    """Quote an identifier. Only slugs from the whitelist reach here; the check is defence in depth."""
    if not identifier.replace("_", "").isalnum():
        raise BadRequest(f"unsafe identifier {identifier!r}")
    return f'"{identifier}"'


def _key_col(d: Dimension, match: str) -> str:
    return q(d.slug + CK_SUFFIX) if match == "raw" else q(d.slug)


def _label_expr(d: Dimension) -> str:
    return f"COALESCE({q(d.slug + RAW_SUFFIX)}, {q(d.slug)})"


def _filter_sql(s: _Sql, f: ResolvedFilter, match: str) -> str:
    col = _key_col(f.dim, match)
    parts: list[str] = []
    if f.include is not None:
        vals = [v for v in f.include if v is not None]
        has_null = len(vals) != len(f.include)
        alts = ([f"{col} IN ({s.binds(vals)})"] if vals else []) + ([f"{col} IS NULL"] if has_null else [])
        parts.append("(" + " OR ".join(alts) + ")" if alts else "1 = 0")
    if f.exclude is not None and f.exclude:
        vals = [v for v in f.exclude if v is not None]
        has_null = len(vals) != len(f.exclude)
        if has_null:
            parts.append(
                f"({col} IS NOT NULL AND {col} NOT IN ({s.binds(vals)}))" if vals else f"{col} IS NOT NULL"
            )
        else:
            parts.append(f"({col} IS NULL OR {col} NOT IN ({s.binds(vals)}))")
    return " AND ".join(parts) if parts else "1 = 1"


def _where(s: _Sql, load_id: str, r: Resolved, extra: str = "") -> str:
    clauses = [f"{q('load_id')} = {s.bind(load_id)}"]
    if r.row_types is not None:
        clauses.append(f"{q('b')} IN ({s.binds(list(r.row_types))})")
    clauses += [_filter_sql(s, f, r.match) for f in r.filters]
    if extra:
        clauses.append(extra)
    return " AND ".join(clauses)


def _part_expr(s: _Sql, m: Measure, row_types: tuple[str, ...] | None) -> str:
    assert m.slug is not None
    col = q(m.slug)
    base = f"CASE WHEN {col} IS NOT NULL THEN 1 ELSE 0 END" if m.kind == "count_nonblank" else col
    if row_types is None:
        return base
    return f"CASE WHEN {q('b')} IN ({s.binds(list(row_types))}) THEN {base} END"


def _measure_sql(s: _Sql, om: OutMeasure) -> str:
    if len(om.parts) == 1:
        inner = _part_expr(s, om.parts[0], om.row_types)
    else:
        inner = " + ".join(f"COALESCE({_part_expr(s, p, om.row_types)}, 0)" for p in om.parts)
    return f"COALESCE(SUM({inner}), 0)"


def compile_aggregate(
    request: AggregateRequest | dict[str, Any] | Resolved,
    load_id: str,
    *,
    layer: SemanticLayer | None = None,
    paramstyle: ParamStyle = "qmark",
    table: str = "fact",
) -> Compiled:
    """-> (sql, params). Columns: g0..gN (group keys), m0..mM (measures), _n, _first. ``load_id`` is bound."""
    r = request if isinstance(request, Resolved) else resolve(request, layer)
    s = _Sql(paramstyle)
    sel = [f"{_key_col(d, r.match)} AS g{i}" for i, d in enumerate(r.group)]
    sel += [f"{_measure_sql(s, m)} AS m{i}" for i, m in enumerate(r.measures)]
    sel += ['COUNT(*) AS "_n"', f'MIN({q("row_id")}) AS "_first"']
    where = _where(s, load_id, r)
    sql = f"SELECT {', '.join(sel)} FROM {q(table)} WHERE {where}"
    if r.group:
        sql += " GROUP BY " + ", ".join(_key_col(d, r.match) for d in r.group)
    order: list[str] = []
    for o in r.request.order_by:
        if o.by == "_first_row":
            ref = f"MIN({q('row_id')})"
        elif o.by in r.request.group_by:
            ref = f"g{r.request.group_by.index(o.by)}"
        else:
            ref = f"m{[m.alias for m in r.measures].index(o.by)}"
        order.append(f"{ref} {o.direction.upper()}")
    order.append(f"MIN({q('row_id')}) ASC")  # deterministic tie-break = first appearance in Book1
    sql += " ORDER BY " + ", ".join(order)
    if r.request.limit is not None:
        sql += f" LIMIT {s.bind(r.request.limit)}"
    return Compiled(sql, tuple(s.params))


def compile_labels(
    request: AggregateRequest | dict[str, Any] | Resolved,
    load_id: str,
    dim: str,
    *,
    layer: SemanticLayer | None = None,
    paramstyle: ParamStyle = "qmark",
    table: str = "fact",
) -> Compiled:
    """(key, raw label, first row_id) per distinct pair; the caller keeps, per key, the label with the lowest
    first row (= Excel pivot item display). Plain GROUP BY: no window function, cheap on wide rows."""
    r = request if isinstance(request, Resolved) else resolve(request, layer)
    d = next(x for x in r.group if x.name == dim)
    s = _Sql(paramstyle)
    key, lab = _key_col(d, "raw"), _label_expr(d)
    sql = (
        f"SELECT {key} AS k, {lab} AS lab, MIN({q('row_id')}) AS first_row FROM {q(table)} "
        f"WHERE {_where(s, load_id, r, f'{key} IS NOT NULL')} GROUP BY {key}, {lab}"
    )
    return Compiled(sql, tuple(s.params))


def compile_rows(
    request: AggregateRequest | dict[str, Any] | Resolved,
    load_id: str,
    page: int,
    page_size: int,
    *,
    layer: SemanticLayer | None = None,
    paramstyle: ParamStyle = "qmark",
    table: str = "fact",
) -> tuple[Compiled, Compiled, list[str]]:
    """-> (page query, count query, output column names). Columns: row_id, every dimension, requested measures."""
    layer = layer or load_layer()
    r = request if isinstance(request, Resolved) else resolve(request, layer, allow_no_measures=True)
    if r.group:
        raise BadRequest("rows() does not take group_by")
    page_size = max(1, min(int(page_size), MAX_PAGE_SIZE))
    page = max(0, int(page))
    cols = ["row_id", *layer.dimensions]
    for om in r.measures:
        cols += [p.name for p in om.parts if p.name not in cols]
    if not r.measures:
        cols += [m.name for m in layer.measures.values() if m.queryable and m.additive and m.kind == "column"]
    slug = {**layer.slugs, "row_id": "row_id"}
    s = _Sql(paramstyle)
    sel = ", ".join(f"{q(slug[c])} AS c{i}" for i, c in enumerate(cols))
    sql = f"SELECT {sel} FROM {q(table)} WHERE {_where(s, load_id, r)} ORDER BY {q('row_id')}"
    sql += f" LIMIT {s.bind(page_size)} OFFSET {s.bind(page * page_size)}"
    c = _Sql(paramstyle)
    count = f"SELECT COUNT(*) FROM {q(table)} WHERE {_where(c, load_id, r)}"
    return Compiled(sql, tuple(s.params)), Compiled(count, tuple(c.params)), cols


def compile(  # noqa: A001 - public name required by the contract
    request: AggregateRequest | dict[str, Any], load_id: str | None = None, **kw: Any
) -> tuple[str, tuple[Any, ...]]:
    """Public entry point: ``compile(request) -> (sql, params)`` (aggregate query, load id bound)."""
    lid = load_id or coerce_request(request).load_id
    if not lid:
        raise BadRequest("compile() needs a load_id (argument or request.load_id)")
    c = compile_aggregate(request, lid, **kw)
    return c.sql, c.params
