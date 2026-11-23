"""FROZEN oracle: the pre-ADR-0024 pandas view evaluation (groupby on the in-memory fact), kept verbatim
as an independent reference for parity tests. Do not 'improve' it; it is the baseline.

TRACE: ADR-0024 parity gate
"""

from __future__ import annotations

import pandas as pd

from app.engine.kpis import BASE_MEASURES, KPI_BY_KEY, PORTFOLIO_COUNT, compute_kpis
from app.engine.views import FilterDef, ViewDef, _dim_labels, _key, _kpi_keys, apply_filters, resolve


def legacy_nodes(df, view: ViewDef, defs, global_filters=None) -> dict[tuple, dict]:
    """path -> {'kpis': {...}, 'sums': {...}, 'order': n} (children order = first appearance in Book1)."""
    if view.source_view:
        view = resolve(view, defs)
    match = view.match
    data = apply_filters(df, global_filters, match) if global_filters else df
    vf = dict(view.filters)
    for dim, items in view.hidden_row_items.items():
        prev = vf.get(dim)
        exc = list(items) + (list(prev.exclude) if prev and prev.exclude else [])
        vf[dim] = FilterDef(include=prev.include if prev else None, exclude=exc)
    data = apply_filters(data, vf, match)
    keys = _kpi_keys(view)
    work = data[list(BASE_MEASURES)].copy()
    if any(KPI_BY_KEY[k].inputs == (PORTFOLIO_COUNT,) for k in keys):
        work[PORTFOLIO_COUNT] = data["Portfolio"].notna().astype("float64")
    labels = {}
    for i, dim in enumerate(view.rows):
        lab = _dim_labels(data, dim, match)
        k = _key(lab, match)
        first = pd.DataFrame({"k": k, "lab": lab.astype("object").where(lab.notna(), None)})
        labels[f"__k{i}"] = pd.Series(
            first.dropna(subset=["k"]).drop_duplicates("k").set_index("k")["lab"].to_dict()
        )
        work[f"__k{i}"] = k
    cols = [c for c in work.columns if not c.startswith("__k")]
    out = {(): {"sums": {c: float(work[c].sum()) for c in cols}, "order": 0}}
    for lvl in range(1, len(view.rows) + 1):
        kc = [f"__k{i}" for i in range(lvl)]
        g = work.groupby(kc, dropna=False, sort=False)[cols].sum()
        for n, (idx, row) in enumerate(zip(g.index, g.to_dict("records"), strict=True)):
            idx = idx if isinstance(idx, tuple) else (idx,)
            path = tuple(None if pd.isna(v) else labels[c].get(v, v) for c, v in zip(kc, idx, strict=True))
            out[path] = {"sums": row, "order": n}
    for node in out.values():
        node["kpis"] = compute_kpis(node["sums"], keys)
    return out
