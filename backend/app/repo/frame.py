"""pandas executor of the semantic request (ParquetRepository + in-memory DataFrames).

Same contract and same guardrails (``semantic.compiler.resolve``) as the SQL path; this is the parity
reference. Excel-pivot matching (``match="raw"``): raw labels, case-folded keys, blank and "0" are
categories, display label = raw label of the first row of the key.

TRACE: ADR-0024; K-013, K-014, K-018; TDS §5.3
"""

from __future__ import annotations

from typing import Any

import pandas as pd

from app.ingest.normalise import RAW_SUFFIX
from app.semantic.compiler import Resolved, ResolvedFilter, resolve
from app.semantic.layer import SemanticLayer, load_layer
from app.semantic.request import MAX_PAGE_SIZE, AggregateRequest, Label


def labels_of(df: pd.DataFrame, dim: str, match: str) -> pd.Series:
    col = dim + RAW_SUFFIX if match == "raw" and dim + RAW_SUFFIX in df.columns else dim
    return df[col]


def keys_of(labels: pd.Series, match: str) -> pd.Series:
    """Grouping key: casefolded for raw (Excel pivot items are case-insensitive)."""
    s = labels.astype("object").where(labels.notna(), None)
    if match == "raw":
        return s.map(lambda v: None if v is None else v.casefold())
    return s


def isin_with_blank(key: pd.Series, items: tuple[Label, ...]) -> pd.Series:
    m = key.isin({v for v in items if v is not None})
    return m | key.isna() if None in items else m


def apply_filters(df: pd.DataFrame, filters: tuple[ResolvedFilter, ...], match: str) -> pd.DataFrame:
    if not filters:
        return df
    mask = pd.Series(True, index=df.index)
    for f in filters:
        key = keys_of(labels_of(df, f.dim.name, match), match)
        if f.include is not None:
            mask &= isin_with_blank(key, f.include)
        if f.exclude is not None:
            mask &= ~isin_with_blank(key, f.exclude)
    return df[mask]


def _scoped(df: pd.DataFrame, r: Resolved) -> pd.DataFrame:
    data = df if r.row_types is None else df[df["B"].isin(r.row_types)]
    return apply_filters(data, r.filters, r.match)


def _measure_series(data: pd.DataFrame, om: Any) -> pd.Series:
    total: pd.Series | None = None
    for p in om.parts:
        col = data["Portfolio"].notna().astype("float64") if p.kind == "count_nonblank" else data[p.name]
        if om.row_types is not None:
            col = col.where(data["B"].isin(om.row_types), other=float("nan"))
        total = col if total is None else total.fillna(0.0) + col.fillna(0.0)
    assert total is not None
    return total.astype("float64")


def aggregate_frame(df: pd.DataFrame, request: AggregateRequest | dict[str, Any]) -> list[dict[str, Any]]:
    r = resolve(request)
    data = _scoped(df, r)
    units = r.units
    work = pd.DataFrame({om.alias: _measure_series(data, om) for om in r.measures}, index=data.index)
    work["__rid"] = range(len(data))  # position within the filtered frame (order proxy)
    pos = pd.Series(df.index.get_indexer(data.index), index=data.index)  # position in the load = row_id
    aliases = [om.alias for om in r.measures]
    if not r.group:
        sums = {a: float(work[a].sum()) for a in aliases}
        first = int(pos.min()) if len(pos) else None
        return [{**sums, "_units": units, "_n_rows": len(data), "_first_row": first}]
    kc = []
    labels: dict[str, dict[Any, Label]] = {}
    for i, d in enumerate(r.group):
        lab = labels_of(data, d.name, r.match)
        key = keys_of(lab, r.match)
        work[f"__k{i}"] = key
        kc.append(f"__k{i}")
        frame = pd.DataFrame({"k": key, "lab": lab.astype("object").where(lab.notna(), None)})
        labels[d.name] = frame.dropna(subset=["k"]).drop_duplicates("k").set_index("k")["lab"].to_dict()
    work["__pos"] = pos
    g = work.groupby(kc, dropna=False, sort=False).agg(
        **{a: (a, "sum") for a in aliases}, __n=("__rid", "size"), __first=("__pos", "min")
    )
    out: list[dict[str, Any]] = []
    for idx, row in zip(g.index, g.to_dict("records"), strict=True):
        idx = idx if isinstance(idx, tuple) else (idx,)
        rec: dict[str, Any] = {
            d.name: None if pd.isna(v) else labels[d.name].get(v, v)
            for d, v in zip(r.group, idx, strict=True)
        }
        rec.update({a: float(row[a]) for a in aliases})
        rec.update({"_units": units, "_n_rows": int(row["__n"]), "_first_row": int(row["__first"])})
        out.append(rec)
    return _order(out, r)


def _order(rows: list[dict[str, Any]], r: Resolved) -> list[dict[str, Any]]:
    rows = sorted(rows, key=lambda x: x["_first_row"])
    for o in reversed(r.request.order_by):
        # NULL sorts first ascending (like SQLite); the engine re-sorts anyway (Postgres differs: NULLS LAST)
        rows = sorted(
            rows,
            key=lambda x, b=o.by: (x[b] is not None, x[b] if x[b] is not None else 0),
            reverse=o.direction == "desc",
        )
    return rows[: r.request.limit] if r.request.limit else rows


def rows_frame(
    df: pd.DataFrame,
    request: AggregateRequest | dict[str, Any],
    page: int,
    page_size: int,
    layer: SemanticLayer | None = None,
) -> dict[str, Any]:
    layer = layer or load_layer()
    r = resolve(request, layer, allow_no_measures=True)
    page_size = max(1, min(int(page_size), MAX_PAGE_SIZE))
    page = max(0, int(page))
    data = _scoped(df, r)
    cols = list(layer.dimensions)
    for om in r.measures:
        cols += [p.name for p in om.parts if p.name not in cols]
    if not r.measures:
        cols += [m.name for m in layer.measures.values() if m.queryable and m.additive and m.kind == "column"]
    pos = df.index.get_indexer(data.index)
    chunk = data[cols].iloc[page * page_size : (page + 1) * page_size]
    recs = chunk.astype("object").where(chunk.notna(), None).to_dict("records")
    for rec, rid in zip(recs, pos[page * page_size : (page + 1) * page_size], strict=True):
        rec["row_id"] = int(rid)
    return {
        "rows": recs,
        "total": len(data),
        "page": page,
        "page_size": page_size,
        "capped": len(data) > (page + 1) * page_size,
    }
