"""Drill-down (FR-07): children + paginated Book1 rows (needed columns only) + the formula string.

TRACE: REQ FR-07 (TDS §8); invariant §9.1
"""

from __future__ import annotations

import pandas as pd

from app.agents.diagnostico.engine import fmt_num, fmt_unit
from app.engine.views import ViewDef, ViewNode

ID_COLUMNS = ["B", "Service Group", "Customer Name", "Contract Name"]
SORT_BY = "Revenue"


def formula(node: ViewNode, rv: ViewDef, rows: int, path_text: str) -> str:
    s, k = node.sums, node.kpis

    def money(key: str) -> str:
        return fmt_unit(k.get(key), "k$")

    parts = [
        f"Nodo {path_text or 'total'}: suma de {rows} filas de Book1 (filtros globales y de vista aplicados)"
    ]
    for key in ("Revenue", "Sales", "Missing Revenues"):
        if key in k:
            parts.append(f"{key} = Σ {key} = {money(key)}")
    if "CCI%" in k:
        parts.append(
            f"CCI% = Σ Contract CI / Σ Revenue = {fmt_num(s.get('Contract CI', 0.0), 2)} / "
            f"{fmt_num(s.get('Revenue', 0.0), 2)} = {fmt_unit(k['CCI%'], 'ratio')} (ratio sobre sumas, K-013)"
        )
    for key in ("Revenue B/(W) Plan", "Sales B/(W) Plan"):
        if key in k:
            parts.append(f"{key} = Σ columna {key} de Book1 = {money(key)} (variante estándar, ADR-0003)")
    for key in ("Revenue B/(W) Plan Operations", "Sales B/(W) Plan Operations"):
        if key in k:
            parts.append(f"{key} = Σ columna {key} de Book1 = {money(key)} (variante Operations, ADR-0003)")
    if "CCI% B/(W) Plan" in k:
        parts.append(f"CCI% B/(W) Plan = CCI% − CCI% Plan = {fmt_unit(k['CCI% B/(W) Plan'], 'pp')}")
    return " · ".join(parts)


def needed_columns(rv: ViewDef) -> list[str]:
    from app.api.nodes import view_kpi_inputs

    cols = list(dict.fromkeys(ID_COLUMNS + rv.rows))
    return cols + [c for c in view_kpi_inputs(rv, {}) if c not in cols]


def page_rows(rows: pd.DataFrame, columns: list[str], page: int, page_size: int) -> list[dict]:
    cols = [c for c in columns if c in rows.columns]
    ordered = rows.sort_values(SORT_BY, ascending=False, na_position="last", kind="mergesort")
    chunk = ordered.iloc[(page - 1) * page_size : page * page_size][cols]
    out = []
    for rec in chunk.to_dict("records"):
        out.append(
            {
                k: (
                    None
                    if v is None or (isinstance(v, float) and v != v)
                    else (v if isinstance(v, str) else float(v))
                )
                for k, v in rec.items()
            }
        )
    return out
