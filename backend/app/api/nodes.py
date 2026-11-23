"""ViewNode <-> API conversion, path encoding, node lookup and the Book1 rows behind a node.

Path = labels joined with ' › ' ('' = root, '∅' = blank label). Composite lenses prefix the part label.

TRACE: REQ FR-07 (TDS §5.3, §8 drill); invariant §9.1 (children add up to the parent)
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any

import pandas as pd

from app import config_store as CS
from app.agents.diagnostico.engine import encode_path
from app.api import schemas as S
from app.engine.kpis import BASE_MEASURES, KPI_BY_KEY, UNITS
from app.engine.views import FilterDef, ViewDef, ViewNode, apply_filters, merge_filters, resolve
from app.semantic.catalog_v3 import multiple_ratio_keys
from app.semantic.request import MAX_PAGE_SIZE, AggregateRequest, DimFilter

SEP = " › "
BLANK = "∅"
Label = str | None


def decode_path(path: str | None) -> tuple[Label, ...]:
    if not path:
        return ()
    return tuple(None if p == BLANK else p for p in path.split(SEP))


def _eq(a: Label, b: Label) -> bool:
    return a == b or (a is not None and b is not None and a.casefold() == b.casefold())


def find_node(root: ViewNode, path: tuple[Label, ...]) -> ViewNode | None:
    node = root
    for label in path:
        nxt = next((c for c in node.children if _eq(c.label, label)), None)
        if nxt is None:
            return None
        node = nxt
    return node


# ---------------------------------------------------------------- display columns
@dataclass(frozen=True)
class Column:
    header: str
    kpi: str


def display_columns(
    view: ViewDef, defs: dict[str, ViewDef], primary: dict[str, str] | None = None
) -> list[Column]:
    """(displayed header, KPI key) per column. Summary shows the sheet's own headers (alias reversed).
    In a composite lens, a KPI already shown by the primary part keeps the primary header."""
    rv = resolve(view, defs)
    rev_alias = {v: k for k, v in view.column_aliases.items()} if view.source_view else {}
    cols: list[Column] = []
    for c in rv.columns:
        if UNITS.get(c.kpi) == "count":
            continue  # frontend Unit has no 'count': not exposed (listed as a contract deviation)
        header = (
            primary[c.kpi]
            if primary and c.kpi in primary
            else (c.header if primary else rev_alias.get(c.header, c.header))
        )
        cols.append(Column(header, c.kpi))
    return cols


# ---------------------------------------------------------------- engine -> API
# GILC materiality (F-02, ISSUE-014): |GILC| > 1 (= 100 %, default of gilc_max_abs) or a prior-year base below 50 k€ is "not significant".
GILC_PY_COLUMN = {
    "Sales GILC%": "Sales Prior Year",
    "Rev GILC%": "Revenue Prior Year",
    "Rev GILC% (Missing Rev incl)": "Revenue Prior Year",
}
# Limits are general parameters (config/params.yaml + overrides from /config, ADR-0027): gilc_max_abs, gilc_min_py (k€).
NO_BD_PLAN = "Sin plan de BD"
BW_VARIANT = {
    "Revenue B/(W) Plan": "standard",
    "Sales B/(W) Plan": "standard",
    "Revenue B/(W) Plan Operations": "operations",
    "Sales B/(W) Plan Operations": "operations",
}


def gilc_significance(value: float | None, py: float) -> bool:
    return value is not None and abs(value) <= CS.param("gilc_max_abs") and abs(py) >= CS.param("gilc_min_py")


def _kpi_value(node: ViewNode, kpi: str) -> S.KpiValue:
    v, unit = node.kpis.get(kpi), ("x" if kpi in multiple_ratio_keys() else UNITS[kpi])
    if kpi in GILC_PY_COLUMN:
        py = float(node.sums.get(GILC_PY_COLUMN[kpi], 0.0) or 0.0)
        return S.KpiValue(value=v, unit=unit, significant=gilc_significance(v, py), base_py=py)  # type: ignore[arg-type]
    if kpi == "BD B/(W) Plan":
        if float(node.sums.get("BD Plan", 0.0) or 0.0) == 0.0:
            return S.KpiValue(value=None, unit=unit, note=NO_BD_PLAN)  # type: ignore[arg-type]
        return S.KpiValue(value=v, unit=unit, unit_assumed=True)  # type: ignore[arg-type]
    return S.KpiValue(value=v, unit=unit, variant=BW_VARIANT.get(kpi))  # type: ignore[arg-type]


def kpi_map(node: ViewNode, cols: Iterable[Column]) -> dict[str, S.KpiValue]:
    return {c.header: _kpi_value(node, c.kpi) for c in cols if c.kpi in node.kpis}


def label_of(node: ViewNode, fallback: str = "(vacío)") -> str:
    return fallback if node.label is None else str(node.label)


def to_api(
    node: ViewNode,
    cols: list[Column],
    *,
    prefix: tuple[Label, ...] = (),
    base_depth: int = 0,
    level_offset: int = 0,
    depth: int = 2,
    root_label: str | None = None,
    reclass: Callable[[ViewNode], S.Reclass | None] | None = None,
) -> S.ViewNode:
    """`depth` = how many levels of children below `node` are included (TDS §8: depth 2)."""
    rel = node.path[base_depth:]
    kids = (
        [
            to_api(
                c,
                cols,
                prefix=prefix,
                base_depth=base_depth,
                level_offset=level_offset,
                depth=depth - 1,
                reclass=reclass,
            )
            for c in node.children
        ]
        if depth > 0
        else []
    )
    return S.ViewNode(
        path=encode_path(prefix + rel),
        label=root_label if root_label is not None and not rel else label_of(node),
        level=node.level - base_depth + level_offset,
        kpis=kpi_map(node, cols),
        children=kids,
        reclassified=reclass(node) if reclass else None,
    )


# ---------------------------------------------------------------- Book1 rows behind a node
def effective_filters(rv: ViewDef) -> dict[str, FilterDef]:
    """The view's page filters + hidden row items, exactly as build_view applies them."""
    out = dict(rv.filters)
    for dim, items in rv.hidden_row_items.items():
        prev = out.get(dim)
        exc = list(items) + (list(prev.exclude) if prev and prev.exclude else [])
        out[dim] = FilterDef(include=prev.include if prev else None, exclude=exc)
    return out


def node_rows(
    fact: pd.DataFrame,
    view: ViewDef,
    defs: dict[str, ViewDef],
    path: tuple[Label, ...],
    global_filters: dict[str, FilterDef] | None = None,
) -> pd.DataFrame:
    """Book1 rows that make up the cell at `path` (global filters -> view filters -> path)."""
    rv = resolve(view, defs)
    data = apply_filters(fact, global_filters, rv.match) if global_filters else fact
    data = apply_filters(data, effective_filters(rv), rv.match)
    row_filters = {dim: FilterDef(include=[label]) for dim, label in zip(rv.rows, path, strict=False)}
    return apply_filters(data, row_filters, rv.match) if row_filters else data


# ---------------------------------------------------------------- the same rows through the repository (ADR-0024)
def _dim_filters(merged: dict[str, FilterDef]) -> dict[str, DimFilter]:
    return {
        d: DimFilter(
            None if f.include is None else tuple(f.include), None if f.exclude is None else tuple(f.exclude)
        )
        for d, f in merged.items()
    }


def node_filters(
    view: ViewDef,
    defs: dict[str, ViewDef],
    path: tuple[Label, ...],
    global_filters: dict[str, FilterDef] | None = None,
    extra: dict[str, FilterDef] | None = None,
) -> dict[str, DimFilter]:
    """Semantic-request filters of the cell at `path`: global -> view page filters -> hidden items -> path
    (-> `extra`), merged exactly like build_view so the rows add up to the node's figures."""
    rv = resolve(view, defs)
    hidden = {dim: FilterDef(exclude=list(items)) for dim, items in rv.hidden_row_items.items()}
    row = {dim: FilterDef(include=[label]) for dim, label in zip(rv.rows, path, strict=False)}
    return _dim_filters(
        merge_filters(global_filters or {}, dict(rv.filters), hidden, row, extra or {}, match=rv.match)
    )


def node_grouped(
    repo: Any,
    load_id: str,
    view: ViewDef,
    defs: dict[str, ViewDef],
    path: tuple[Label, ...],
    global_filters: dict[str, FilterDef] | None,
    dims: list[str],
) -> pd.DataFrame:
    """Sums of every KPI input per `dims[0]` label under the node, via repo.aggregate (no full fact in memory).
    Same shape the Diagnóstico `_from_rows` reads from the Book1 rows (dimension column + BASE_MEASURES)."""
    rv = resolve(view, defs)
    req = AggregateRequest(
        measures=tuple(BASE_MEASURES),
        group_by=tuple(dims[:1]),
        filters=node_filters(view, defs, path, global_filters),
        load_id=load_id,
        match=rv.match,
    )
    return pd.DataFrame(repo.aggregate(req)).drop(
        columns=["_units", "_n_rows", "_first_row"], errors="ignore"
    )


def node_rows_page(
    repo: Any,
    load_id: str,
    view: ViewDef,
    defs: dict[str, ViewDef],
    path: tuple[Label, ...],
    global_filters: dict[str, FilterDef] | None,
    columns: list[str],
) -> pd.DataFrame:
    """Book1 rows behind a node, ONLY `columns`, read page by page through repo.rows (the 107-column fact is
    never materialised). Row order = Book1 order, like the fact frame."""
    rv = resolve(view, defs)
    measures = [c for c in columns if c in BASE_MEASURES]
    req = AggregateRequest(
        measures=tuple(measures),
        filters=node_filters(view, defs, path, global_filters),
        load_id=load_id,
        match=rv.match,
    )
    keep = list(columns)
    parts: list[pd.DataFrame] = []
    page = 0
    while True:
        res = repo.rows(req, page, MAX_PAGE_SIZE)
        parts.append(pd.DataFrame([{c: r.get(c) for c in keep} for r in res["rows"]], columns=keep))
        if not res["capped"]:
            break
        page += 1
    return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=keep)


def view_kpi_inputs(view: ViewDef, defs: dict[str, ViewDef]) -> list[str]:
    cols: list[str] = []
    for c in resolve(view, defs).columns:
        for i in KPI_BY_KEY[c.kpi].inputs:
            if i not in cols and not i.startswith("Portfolio"):
                cols.append(i)
    return cols
