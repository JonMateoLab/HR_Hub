"""KPI formulas of the PRD Close: ONE call site per displayed quantity (compute_kpis).

Literal Excel calculated fields (K-012) evaluated on the SUMS of a group (K-013), never as
a sum of ratios. Each KPI declares its unit (k$, k€, ratio, pp, count) and the Book1 columns it
reads, so tests can assert that k$ and k€ are never mixed (non-negotiable 4, K-030).

``pp`` values are stored as fractions (0.01 = 1 pp); the UI multiplies by 100.
A KPI that Excel shows as #DIV/0! is returned as ``None`` (+ DQ flag), never as a made-up number.

TRACE: REQ FR-03, FR-04 (TDS §5.2); TASK T1-kpis; K-012, K-013, K-015, K-030, K-031
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Literal

Unit = Literal["k$", "k€", "ratio", "pp", "count"]
Sums = Mapping[str, float]

# Pseudo-measure computed by the view engine: COUNT of non-blank Portfolio (Client Detail).
PORTFOLIO_COUNT = "Portfolio count"

# Currency of every Book1 measure used by a KPI (K-030: Restated / Prior Year are local-currency k€).
COLUMN_CURRENCY: dict[str, str] = {
    "Sales": "k$",
    "Revenue": "k$",
    "Contract CI": "k$",
    "Sales Restated": "k€",
    "Sales Prior Year": "k€",
    "Revenue Restated": "k€",
    "Revenue Prior Year": "k€",
    "Contract CI Prior Year": "k€",
    "Contract CI Plan": "k$",
    "Revenue Plan": "k$",
    "Sales B/(W) Plan": "k$",
    "Revenue B/(W) Plan": "k$",
    "Sales B/(W) Plan Operations": "k$",
    "Revenue B/(W) Plan Operations": "k$",
    "Missing Revenues": "k$",
    "Missing CCI": "k$",
    "Business Development": "k$",
    "BD Plan": "k€",
    "BD Actual restated": "k€",
    "Current FYQ1 Backlog": "k$",
    "Current FYQ2 Backlog": "k$",
    "Current FYQ3 Backlog": "k$",
    "Current FYQ4 Backlog": "k$",
    "Current FY Backlog": "k$",
    "Next FY Backlog": "k$",
    "Total Backlog": "k$",
    "CTD Rev": "k$",
    "CTD Contract CI": "k$",
    "EAC Rev": "k$",
    "EAC Contract CI": "k$",
    PORTFOLIO_COUNT: "count",
}


ZERO_EPS = 1e-9


def _s(sums: Sums, col: str) -> float:
    """Group sum of a column. NaN -> 0 (empty = 0). Float residue from cancelling rows (|x| < 1e-9)
    is snapped to 0 like Excel does, otherwise IF(PY=0,...) guards fail on 1e-13 noise."""
    v = sums.get(col, 0.0)
    if v is None or v != v or abs(v) < ZERO_EPS:
        return 0.0
    return float(v)


def _div(num: float, den: float) -> float:
    """IF(den=0, 0, num/den) — the literal Excel guard."""
    return 0.0 if den == 0 else num / den


@dataclass(frozen=True)
class KpiSpec:
    key: str
    unit: Unit
    inputs: tuple[str, ...]
    fn: Callable[[Sums], float | None]
    # For ratio / pp KPIs: (numerator columns, denominator columns) pairs; both sides of each
    # pair must be in the same currency (checked by tests).
    ratio_pairs: tuple[tuple[tuple[str, ...], tuple[str, ...]], ...] = ()
    note: str = ""
    aliases: tuple[str, ...] = field(default=())


def _cci_pct(s: Sums) -> float:
    return _div(_s(s, "Contract CI"), _s(s, "Revenue"))


def _cci_pct_plan(s: Sums) -> float:
    return _div(_s(s, "Contract CI Plan"), _s(s, "Revenue Plan"))


def _cci_pct_lfy(s: Sums) -> float:
    return _div(_s(s, "Contract CI Prior Year"), _s(s, "Revenue Prior Year"))


def _rev_total(s: Sums) -> float:
    return _s(s, "Revenue") + _s(s, "Missing Revenues")


def _rev_gilc_incl_mr(s: Sums) -> float | None:
    py = _s(s, "Revenue Prior Year")
    if py == 0:
        return 0.0
    rev = _s(s, "Revenue")
    if rev == 0:
        return None  # Excel #DIV/0! (RevTot*Restated/Revenue) -> DQ flag, not a number
    return (_rev_total(s) * _s(s, "Revenue Restated") / rev) / py - 1


def _passthrough(col: str) -> Callable[[Sums], float]:
    return lambda s: _s(s, col)


def _base(key: str, col: str, unit: Unit) -> KpiSpec:
    return KpiSpec(key, unit, (col,), _passthrough(col))


KPI_SPECS: tuple[KpiSpec, ...] = (
    _base("Sales", "Sales", "k$"),
    _base("Revenue", "Revenue", "k$"),
    _base("Contract CI", "Contract CI", "k$"),
    KpiSpec(
        "CCI%", "ratio", ("Contract CI", "Revenue"), _cci_pct, ratio_pairs=((("Contract CI",), ("Revenue",)),)
    ),
    KpiSpec(
        "B2B",
        "ratio",
        ("Sales", "Revenue"),
        lambda s: _div(_s(s, "Sales"), _s(s, "Revenue")),
        ratio_pairs=((("Sales",), ("Revenue",)),),
    ),
    KpiSpec(
        "Sales GILC%",
        "ratio",
        ("Sales Restated", "Sales Prior Year"),
        lambda s: (
            0.0 if _s(s, "Sales Prior Year") == 0 else _s(s, "Sales Restated") / _s(s, "Sales Prior Year") - 1
        ),
        ratio_pairs=((("Sales Restated",), ("Sales Prior Year",)),),
        note="k€/k€ (K-030/031)",
    ),
    KpiSpec(
        "Rev GILC%",
        "ratio",
        ("Revenue Restated", "Revenue Prior Year"),
        lambda s: (
            0.0
            if _s(s, "Revenue Prior Year") == 0
            else _s(s, "Revenue Restated") / _s(s, "Revenue Prior Year") - 1
        ),
        ratio_pairs=((("Revenue Restated",), ("Revenue Prior Year",)),),
        note="k€/k€ (K-030/031)",
    ),
    _base("Sales B/(W) Plan", "Sales B/(W) Plan", "k$"),
    _base("Revenue B/(W) Plan", "Revenue B/(W) Plan", "k$"),
    _base("Sales B/(W) Plan Operations", "Sales B/(W) Plan Operations", "k$"),
    _base("Revenue B/(W) Plan Operations", "Revenue B/(W) Plan Operations", "k$"),
    KpiSpec(
        "CCI% Plan",
        "ratio",
        ("Contract CI Plan", "Revenue Plan"),
        _cci_pct_plan,
        ratio_pairs=((("Contract CI Plan",), ("Revenue Plan",)),),
    ),
    KpiSpec(
        "CCI% B/(W) Plan",
        "pp",
        ("Contract CI", "Revenue", "Contract CI Plan", "Revenue Plan"),
        lambda s: _cci_pct(s) - _cci_pct_plan(s),
        ratio_pairs=((("Contract CI",), ("Revenue",)), (("Contract CI Plan",), ("Revenue Plan",))),
    ),
    KpiSpec(
        "CCI% LFY",
        "ratio",
        ("Contract CI Prior Year", "Revenue Prior Year"),
        _cci_pct_lfy,
        ratio_pairs=((("Contract CI Prior Year",), ("Revenue Prior Year",)),),
    ),
    KpiSpec(
        "CCI% B/(W) LFY",
        "pp",
        ("Contract CI", "Revenue", "Contract CI Prior Year", "Revenue Prior Year"),
        lambda s: _cci_pct(s) - _cci_pct_lfy(s),
        ratio_pairs=(
            (("Contract CI",), ("Revenue",)),
            (("Contract CI Prior Year",), ("Revenue Prior Year",)),
        ),
        note="CCI% (k$/k$) minus CCI% LFY (k€/k€): both ratios, so no currency is mixed",
    ),
    KpiSpec(
        "Revenue B/(W) LFY",
        "k€",
        ("Revenue Restated", "Revenue Prior Year"),
        lambda s: _s(s, "Revenue Restated") - _s(s, "Revenue Prior Year"),
        note="Restated - Prior Year, k€ (K-030): the absolute vs-LFY move that GILC% expresses as a ratio",
    ),
    KpiSpec(
        "Sales B/(W) LFY",
        "k€",
        ("Sales Restated", "Sales Prior Year"),
        lambda s: _s(s, "Sales Restated") - _s(s, "Sales Prior Year"),
        note="Restated - Prior Year, k€ (K-030)",
    ),
    _base("Missing Revenues", "Missing Revenues", "k$"),
    KpiSpec("Rev Total (Incl. Missing Rev)", "k$", ("Revenue", "Missing Revenues"), _rev_total),
    KpiSpec(
        "Rev GILC% (Missing Rev incl)",
        "ratio",
        ("Revenue", "Missing Revenues", "Revenue Restated", "Revenue Prior Year"),
        _rev_gilc_incl_mr,
        ratio_pairs=(
            (("Revenue", "Missing Revenues"), ("Revenue",)),
            (("Revenue Restated",), ("Revenue Prior Year",)),
        ),
        note="RevTot/Revenue is k$/k$; Restated/PY is k€/k€; Revenue=0 with PY!=0 -> None (#DIV/0!)",
    ),
    KpiSpec(
        "CCI% (incl. Missing Rev)",
        "ratio",
        ("Contract CI", "Missing CCI", "Revenue", "Missing Revenues"),
        lambda s: _div(_s(s, "Contract CI") + _s(s, "Missing CCI"), _rev_total(s)),
        ratio_pairs=((("Contract CI", "Missing CCI"), ("Revenue", "Missing Revenues")),),
    ),
    _base("Business Development", "Business Development", "k$"),
    KpiSpec(
        "BD% Rev",
        "ratio",
        ("Business Development", "Revenue"),
        lambda s: _div(_s(s, "Business Development"), _s(s, "Revenue")),
        ratio_pairs=((("Business Development",), ("Revenue",)),),
        note="BD / Revenue, ambos k$, sobre las SUMAS del grupo (ADR-0032); BD Plan/Actual restated (k€) no intervienen",
    ),
    KpiSpec(
        "BD B/(W) Plan",
        "k€",
        ("BD Plan", "BD Actual restated"),
        lambda s: _s(s, "BD Plan") - _s(s, "BD Actual restated"),
        note="BD Plan - BD Actual restated, literal K-012; both treated as local currency",
    ),
    _base("Current FYQ1 Backlog", "Current FYQ1 Backlog", "k$"),
    _base("Current FYQ2 Backlog", "Current FYQ2 Backlog", "k$"),
    _base("Current FYQ3 Backlog", "Current FYQ3 Backlog", "k$"),
    _base("Current FYQ4 Backlog", "Current FYQ4 Backlog", "k$"),
    _base("Current FY Backlog", "Current FY Backlog", "k$"),
    _base("Next FY Backlog", "Next FY Backlog", "k$"),
    _base("Total Backlog", "Total Backlog", "k$"),
    _base("CTD Rev", "CTD Rev", "k$"),
    KpiSpec(
        "CTD CCI% LM",
        "ratio",
        ("CTD Contract CI", "CTD Rev"),
        lambda s: _div(_s(s, "CTD Contract CI"), _s(s, "CTD Rev")),
        ratio_pairs=((("CTD Contract CI",), ("CTD Rev",)),),
    ),
    _base("EAC Rev", "EAC Rev", "k$"),
    KpiSpec(
        "EAC CCI% LM",
        "ratio",
        ("EAC Contract CI", "EAC Rev"),
        lambda s: _div(_s(s, "EAC Contract CI"), _s(s, "EAC Rev")),
        ratio_pairs=((("EAC Contract CI",), ("EAC Rev",)),),
    ),
    KpiSpec("Count of Portfolio", "count", (PORTFOLIO_COUNT,), _passthrough(PORTFOLIO_COUNT)),
)

KPI_BY_KEY: dict[str, KpiSpec] = {k.key: k for k in KPI_SPECS}
UNITS: dict[str, Unit] = {k.key: k.unit for k in KPI_SPECS}
BASE_MEASURES: tuple[str, ...] = tuple(
    sorted({c for k in KPI_SPECS for c in k.inputs if c != PORTFOLIO_COUNT})
)


def canonical_kpi_key(name: str) -> str:
    """Pivot data-field / cache-field name -> KPI key ('CTD_x000a_Rev' -> 'CTD Rev')."""
    return " ".join(name.replace("_x000a_", " ").split())


def mix_share(part: Sums, total: Sums, col: str) -> float:
    """Mix of one slice: Σcol(slice) / Σcol(total), a ratio of SUMS (K-013), same column on both sides (hence the
    same currency). ``IF(total=0, 0, ...)`` like every Excel ratio. Used by the close draft's TOW / S&C Mix (ADR-0032)."""
    return _div(_s(part, col), _s(total, col))


def compute_kpis(sums: Sums, keys: list[str] | None = None) -> dict[str, float | None]:
    """Pure: KPI values from the SUMS of the base measures of one group (single call site)."""
    chosen = KPI_SPECS if keys is None else [KPI_BY_KEY[k] for k in keys]
    return {k.key: k.fn(sums) for k in chosen}


def zero_denominator_kpis(sums: Sums, keys: list[str] | None = None) -> set[str]:
    """Ratio / pp KPIs whose denominator is 0 in these sums: Excel's `IF(den=0, 0, ...)` shows 0 for them, but the
    quantity is not defined. Presentation layers (close draft) use this to write n/s instead of that 0; the engine
    value itself stays 0.0 for reconciliation parity. Denominator = the sum of the pair's denominator columns."""
    chosen = KPI_SPECS if keys is None else [KPI_BY_KEY[k] for k in keys]
    return {k.key for k in chosen if any(sum(_s(sums, c) for c in den) == 0 for _num, den in k.ratio_pairs)}


def undefined_kpis(values: Mapping[str, float | None]) -> list[str]:
    """KPIs Excel would show as #DIV/0! (value None) -> DQ flag 'no significativo'."""
    return [k for k, v in values.items() if v is None]
