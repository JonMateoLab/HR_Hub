"""Consulta component shapes (table | kpi) built from engine rows: same JSON as `ConsultaTools.make_table/make_kpi`,
so the portal's UiBlock renders them unchanged. Values are `value_obj`s already formatted by the engine.

TRACE: REQ FR-15; ADR-0007, ADR-0032
"""

from __future__ import annotations

from typing import Any

from app.agents.consulta import catalog as C
from app.agents.diagnostico.engine import SMALL_ACCOUNTS
from app.analysis.contracts import stable_hash
from app.api.nodes import BLANK, SEP
from app.close_draft.data import Row
from app.engine.kpis import UNITS

TOOL = "close_draft"


def label_of(x: str | None) -> str:
    if x is None or x == "":
        return "(vacío)"
    return SMALL_ACCOUNTS if x == "0" else C.fence_label(x)


def row_label(r: Row) -> str:
    return " · ".join(label_of(x) for x in r.labels)


def _values(r: Row, keys: list[str]) -> dict[str, Any]:
    return {k: C.value_obj(r.kpis.get(k), C.display_unit(k, UNITS[k])) for k in keys}


def table(
    load_id: str,
    title: str,
    rows: list[Row],
    total: Row,
    keys: list[str],
    *,
    dims: list[str],
    columns: dict[str, str] | None = None,
    n: int | None = None,
) -> dict[str, Any]:
    """`columns` renames a KPI key in the header (e.g. the Operations variant)."""
    shown = rows[:n] if n else rows
    args = {"title": title, "keys": keys, "dims": dims, "load": load_id}
    h = stable_hash(args)
    return {
        "id": f"tb_{h[:10]}",
        "type": "table",
        "title": title,
        "columns": [
            {"key": k, "label": (columns or {}).get(k, k), "unit": C.column_unit(k, UNITS[k])}
            for k in keys
        ],
        "rows": [
            {
                "label": row_label(r),
                "path": SEP.join(BLANK if x is None else str(x) for x in r.labels),
                "values": _values(r, keys),
                "drill_link": None,
            }
            for r in shown
        ],
        "rows_total": len(rows),
        "total": _values(total, keys),
        "source": {"tool": TOOL, "args_hash": h},
    }


def kpi(load_id: str, metric: str, total: Row) -> dict[str, Any]:
    """KPI card: value + variation vs plan (B/(W)) and vs LFY (GILC, k€/k€), as `make_kpi` does."""
    k, s = total.kpis, total.sums
    val = k[metric]
    vs_plan = vs_lfy = None
    if metric in ("Sales", "Revenue"):
        bw = k[f"{metric} B/(W) Plan"]
        plan = val - bw if val is not None and bw is not None else None
        vs_plan = {
            "abs": C.value_obj(bw, "k$"),
            "pct": C.value_obj(
                bw / plan if bw is not None and plan is not None and plan > 0 else None, "ratio"
            ),
        }
        gk = "Sales GILC%" if metric == "Sales" else "Rev GILC%"
        pre = metric
        vs_lfy = {
            # Restated / PY are sums (absent = 0 by definition), so their difference is always defined.
            "abs": C.value_obj(s.get(f"{pre} Restated", 0.0) - s.get(f"{pre} Prior Year", 0.0), "k€"),
            "pct": C.value_obj(k[gk], "ratio"),
            "basis": "vs LFY en k€ (Restated − Prior Year)",
        }
    elif metric == "CCI%":
        vs_plan = {"abs": C.value_obj(k["CCI% B/(W) Plan"], "pp"), "pct": None}
        vs_lfy = {"abs": C.value_obj(k["CCI% B/(W) LFY"], "pp"), "pct": None}
    h = stable_hash({"kpi": metric, "load": load_id, "scope": "close_draft"})
    return {
        "id": f"kp_{h[:10]}",
        "type": "kpi",
        "label": metric,
        "value": C.value_obj(val, C.display_unit(metric, UNITS[metric])),
        "unit": C.column_unit(metric, UNITS[metric]),
        "vs_plan": vs_plan,
        "vs_lfy": vs_lfy,
        "source": {"tool": TOOL, "args_hash": h},
    }
