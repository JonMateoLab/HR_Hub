"""Displayed-precision reconciliation (TDS lesson: numbers reconcile at displayed precision).

The UI shows money to 2 decimals. A split computed on full-precision sums can show parts that do not add
up to the shown total by one cent (Sales: -40.353,54 = -29.007,56 + -11.345,97 on screen). So the total
and the small-accounts part are rounded to the displayed precision and the performance part (and any
"resto" plug) is derived from those rounded figures: the identity holds exactly on screen.
"""

from __future__ import annotations

from collections.abc import Iterable

DISPLAY_DECIMALS = 2


def zero_band(unit: str, display_unit: str | None = None) -> float:
    """Largest |x| (in engine units) that DISPLAYS as 0,00: half the last displayed digit, in the scale the figure is shown at.
    The one precision a sign test («en negativo / positivo») uses for amounts and for percentages alike: k$ / k€ show 2
    decimals (< 0,005); a ratio or pp is shown x 100 with 2 decimals (< 0,00005); a multiple («x») unscaled (< 0,005);
    basis points x 10000 (< 0,0000005)."""
    scaled = unit in ("ratio", "pp") and display_unit != "x"
    scale = 10_000.0 if display_unit == "pb" else 100.0 if scaled else 1.0
    return 0.5 * 10**-DISPLAY_DECIMALS / scale


def at_display(x: float) -> float:
    return round(x, DISPLAY_DECIMALS)


def split_display(total: float, small: float) -> tuple[float, float, float]:
    """(total, performance, small) at displayed precision with total == performance + small exactly."""
    t, s = at_display(total), at_display(small)
    return t, at_display(t - s), s


def plug_display(end: float, start: float, parts: Iterable[float]) -> float:
    """The remaining delta so that start + Σparts + plug == end at displayed precision."""
    return at_display(at_display(end) - at_display(start) - sum(at_display(p) for p in parts))
