"""The semantic-layer request/response contract (PUBLISHED INTERFACE, keep stable).

``FinancialsRepository.aggregate(request)`` takes an :class:`AggregateRequest` (or the equivalent
plain dict, see :func:`coerce_request`) and returns ``list[dict]``:

    one dict per group, **flat**:
      <dim name>      display label of each ``group_by`` dim (``None`` = blank). In ``match="raw"``
                      the label is the raw Book1 text of the first row of the group's case-folded key.
      <measure alias> float sum (``0.0`` when every row is NULL); alias = Book1 column name, or the
                      ``as`` of a sum_of measure
      "_units"        {measure alias: "k$" | "k€" | "count"}
      "_n_rows"       int, rows in the group (after scoping by filters/row_types, before measure scoping)
      "_first_row"    int, ``row_id`` (position in the load) of the first row of the group.
                      Default ordering = ascending ``_first_row`` ("first appearance in Book1").
    Without ``group_by`` exactly one dict (the grand total; zeros if no row matches).

``FinancialsRepository.rows(request, page, page_size)`` returns
``{"rows": [...], "total": int, "page": int, "page_size": int, "capped": bool, "units": {...}}``.

TRACE: ADR-0024; TDS §3-5
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

from app.semantic.errors import BadRequest

Label = str | None
MAX_LIMIT = 100_000
MAX_PAGE_SIZE = 1_000


@dataclass(frozen=True)
class DimFilter:
    """``include``/``exclude`` lists of labels. ``None`` inside a list = blank; ``"0"`` is a label.

    ``include=None`` = no restriction; ``include=[]`` = nothing matches. Both given = AND.
    """

    include: tuple[Label, ...] | None = None
    exclude: tuple[Label, ...] | None = None


@dataclass(frozen=True)
class SumOf:
    """Sum of several measures of the same unit and row type, as one output column (alias ``as_``)."""

    measures: tuple[str, ...]
    as_: str


@dataclass(frozen=True)
class OrderBy:
    by: str  # a group_by dim, a measure alias, or "_first_row"
    direction: Literal["asc", "desc"] = "asc"


@dataclass(frozen=True)
class AggregateRequest:
    measures: tuple[str | SumOf, ...]
    group_by: tuple[str, ...] = ()
    filters: Mapping[str, DimFilter] = field(default_factory=dict)
    load_id: str | None = None  # None = the current load
    row_types: tuple[str, ...] | None = None  # extra row scoping ("MMB" | "EAC" | "Missing Revenues")
    match: Literal["norm", "raw"] = "norm"  # raw = Excel-pivot matching (case-folded raw labels, K-013/K-018)
    order_by: tuple[OrderBy, ...] = ()
    limit: int | None = None


def _labels(v: Any) -> tuple[Label, ...] | None:
    if v is None:
        return None
    if isinstance(v, str):
        return (v,)
    if not isinstance(v, Sequence):
        raise BadRequest(f"filter values must be a list of labels, got {type(v).__name__}")
    out = tuple(v)
    for x in out:
        if x is not None and not isinstance(x, str):
            raise BadRequest(f"filter labels must be strings or null, got {type(x).__name__}")
    return out


def _dim_filter(v: Any) -> DimFilter:
    if isinstance(v, DimFilter):
        return v
    if isinstance(v, Mapping):
        extra = set(v) - {"include", "exclude"}
        if extra:
            raise BadRequest(f"unknown filter keys: {sorted(extra)}")
        return DimFilter(_labels(v.get("include")), _labels(v.get("exclude")))
    return DimFilter(include=_labels(v))  # shorthand: a list/str = include


def coerce_request(obj: AggregateRequest | Mapping[str, Any]) -> AggregateRequest:
    """Accepts the dataclass or a plain dict (JSON-shaped) and returns a validated-shape AggregateRequest."""
    if isinstance(obj, AggregateRequest):
        return obj
    if not isinstance(obj, Mapping):
        raise BadRequest("request must be an AggregateRequest or a dict")
    extra = set(obj) - {
        "measures",
        "group_by",
        "filters",
        "load_id",
        "row_types",
        "match",
        "order_by",
        "limit",
    }
    if extra:
        raise BadRequest(f"unknown request keys: {sorted(extra)}")
    measures: list[str | SumOf] = []
    for m in obj.get("measures") or ():
        if isinstance(m, str | SumOf):
            measures.append(m)
        elif isinstance(m, Mapping) and set(m) <= {"sum_of", "as"} and "sum_of" in m:
            if not m.get("as"):
                raise BadRequest("sum_of measure needs an 'as' alias")
            measures.append(SumOf(tuple(m["sum_of"]), str(m["as"])))
        else:
            raise BadRequest(f"bad measure spec: {m!r}")
    order: list[OrderBy] = []
    for o in obj.get("order_by") or ():
        if isinstance(o, OrderBy):
            order.append(o)
        elif isinstance(o, Mapping) and set(o) <= {"by", "dir"}:
            order.append(OrderBy(str(o["by"]), o.get("dir", "asc")))
        else:
            raise BadRequest(f"bad order_by spec: {o!r}")
    rt = obj.get("row_types")
    limit = obj.get("limit")
    return AggregateRequest(
        measures=tuple(measures),
        group_by=tuple(obj.get("group_by") or ()),
        filters={str(k): _dim_filter(v) for k, v in (obj.get("filters") or {}).items()},
        load_id=obj.get("load_id"),
        row_types=None if rt is None else tuple(rt),
        match=obj.get("match", "norm"),
        order_by=tuple(order),
        limit=None if limit is None else int(limit),
    )
