"""Engine data of the draft: grouped sums via FinancialsRepository.aggregate + compute_kpis on the SUMS (K-013).

No figure is computed anywhere else: the generator reads `Row.kpis` / `Row.sums`.

TRACE: REQ FR-15; non-negotiables 1, 2, 7; K-013; ADR-0024
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.engine.kpis import BASE_MEASURES, KPI_BY_KEY, compute_kpis, zero_denominator_kpis

# The controller's table columns (email images): same order.
TABLE_KEYS: tuple[str, ...] = (
    "Sales",
    "Revenue",
    "Contract CI",
    "CCI%",
    "B2B",
    "Sales GILC%",
    "Rev GILC%",
    "Sales B/(W) Plan",
    "Revenue B/(W) Plan",
    "CCI% B/(W) Plan",
    "CCI% B/(W) LFY",
    "Missing Revenues",
    "Rev Total (Incl. Missing Rev)",
    "Rev GILC% (Missing Rev incl)",
    "CCI% (incl. Missing Rev)",
)
EXTRA_KEYS: tuple[str, ...] = (
    "CCI% Plan",
    "CCI% LFY",
    "Sales B/(W) Plan Operations",
    "Revenue B/(W) Plan Operations",
    "BD% Rev",
)
ALL_KEYS: tuple[str, ...] = (*TABLE_KEYS, *EXTRA_KEYS)
_MEASURES: tuple[str, ...] = tuple(
    dict.fromkeys(c for k in ALL_KEYS for c in KPI_BY_KEY[k].inputs if c in BASE_MEASURES)
)
_LIVE = ("Sales", "Revenue", "Contract CI", "Missing Revenues", "Sales Plan", "Revenue Plan")


@dataclass
class Row:
    labels: tuple[str | None, ...]
    sums: dict[str, float]
    kpis: dict[str, float | None] = field(default_factory=dict)

    @property
    def label(self) -> str | None:
        return self.labels[-1] if self.labels else None


def _row(rec: dict[str, Any], dims: list[str]) -> Row:
    # A sum of absent cells is 0 by definition (nothing booked), so `or 0.0` is right for base measures only.
    sums = {m: float(rec.get(m) or 0.0) for m in _MEASURES}
    kpis = compute_kpis(sums, list(ALL_KEYS))
    for k in zero_denominator_kpis(sums, list(ALL_KEYS)):
        kpis[k] = (
            None  # IF(den=0,0,..) is 0 in the engine (Excel parity) but undefined here: n/s, never "0 %"
        )
    return Row(tuple(rec.get(d) for d in dims), sums, kpis)


def _alive(r: Row) -> bool:
    return any(abs(r.sums.get(m, 0.0)) > 1e-6 for m in _LIVE if m in r.sums) or any(
        abs(v) > 1e-6 for v in r.sums.values()
    )


# Accenture's fiscal year starts in September (Q1 = Sep-Nov, K-014): in that month MTD = QTD = YTD.
FY_FIRST_MONTH = "Sep"


def loaded_months(repo: Any, load_id: str) -> set[str]:
    """Months of the load that carry any figure (blank / "0" months dropped)."""
    rows = repo.aggregate(_request(load_id, ["Month"], None))
    return {str(r["Month"]) for r in rows if r.get("Month") not in (None, "0") and _alive(_row(r, ["Month"]))}


def total(repo: Any, load_id: str, filters: dict[str, list[str]] | None = None) -> Row:
    rec = repo.aggregate(_request(load_id, [], filters))[0]
    return _row(rec, [])


def grouped(
    repo: Any, load_id: str, dims: list[str], filters: dict[str, list[str]] | None = None
) -> list[Row]:
    """Rows per group (blank-only groups dropped), ordered by Revenue desc; the "0" bucket goes last."""
    rows = [_row(r, dims) for r in repo.aggregate(_request(load_id, dims, filters))]
    rows = [r for r in rows if _alive(r)]
    rows.sort(key=lambda r: (any(x == "0" for x in r.labels), -r.sums.get("Revenue", 0.0)))
    return rows


def _request(load_id: str, dims: list[str], filters: dict[str, list[str]] | None) -> dict[str, Any]:
    req: dict[str, Any] = {
        "measures": list(_MEASURES),
        "group_by": dims,
        "load_id": load_id,
        "match": "raw",
    }
    if filters:
        req["filters"] = {d: {"include": v} for d, v in filters.items()}
    return req
