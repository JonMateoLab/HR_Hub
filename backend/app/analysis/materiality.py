"""Materiality of ratio-based rankings (g18): never rank by pp / % / ratio on a tiny base.

A ratio / pp KPI is only comparable between groups whose denominators are material. The bases of a KPI are the
denominators of its `ratio_pairs` (plus the Restated numerator of a vs-LFY pair: «PY or current base»). The
threshold is `rank_min_base` (config/params.yaml, editable in /config), the same number in k$ and k€.

TRACE: REQ FR-11; ADR-0025, ADR-0027; independent evaluation g18 (Q03)
"""

from __future__ import annotations

from app.analysis.contracts import AggregateRow
from app.config_store import effective as CS
from app.engine.kpis import KPI_BY_KEY

# per-group derived figure -> its denominator (the materiality base)
DERIVED_BASE = {
    "Backlog Months": "Revenue",
    "Revenue vs Plan %": "Revenue Plan",
    "Sales vs Plan %": "Sales Plan",
}


def min_base() -> float:
    return CS.param("rank_min_base")


def base_columns(metric: str) -> list[str]:
    """Denominator columns a ratio / pp metric needs to be material ([] for additive k$ / k€ metrics)."""
    if metric in DERIVED_BASE:
        return [DERIVED_BASE[metric]]
    spec = KPI_BY_KEY.get(metric)
    if spec is None or spec.unit not in ("ratio", "pp"):
        return []
    cols: list[str] = []
    for num, den in spec.ratio_pairs:
        cols += den
        if any(c.endswith("Prior Year") for c in den):
            cols += [c for c in num if c.endswith("Restated")]
    return list(dict.fromkeys(cols))


def aux_for(metrics: list[str]) -> list[str]:
    return list(dict.fromkeys(c for m in metrics for c in base_columns(m)))


MAX_PP = 1.0  # fractions: ±100 pp
MAX_RATIO = 10.0  # ±1.000 %


def is_plausible(row: AggregateRow, metric: str) -> bool:
    """A pp beyond ±100 or a ratio beyond ±1.000 % is an artefact of an unstable base, never a ranked result (the
    semantic verifier rejects such figures in an answer, so the analyzer never offers them)."""
    spec = KPI_BY_KEY.get(metric)
    v = row.values.get(metric)
    if spec is None or v is None:
        return True
    return abs(v) <= (MAX_PP if spec.unit == "pp" else MAX_RATIO if spec.unit == "ratio" else float("inf"))


def is_material(row: AggregateRow, metrics: list[str], *, plausible: bool = True) -> bool:
    """Bases above the floor (and, unless `plausible=False`, the ranked value inside ±100 pp / ±1.000 %)."""
    floor = min_base()
    bases_ok = all(abs(row.values[c] or 0.0) >= floor for c in aux_for(metrics) if c in row.values)
    return bool(metrics) and bases_ok and (not plausible or is_plausible(row, metrics[0]))
