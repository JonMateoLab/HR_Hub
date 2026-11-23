"""Displayed-precision identity (golden Q12 caught a one-cent split: −40.353,54 ≠ −29.007,56 + −11.345,97)."""

from hypothesis import given
from hypothesis import strategies as st

from app.analysis.display_precision import at_display, plug_display, split_display

money = st.floats(min_value=-1e7, max_value=1e7, allow_nan=False, allow_infinity=False)


def test_sales_case_from_golden_q12():
    total, perf, small = split_display(-40353.54415, -29007.5641)
    assert (total, perf, small) == (-40353.54, -11345.98, -29007.56)


@given(money, money)
def test_split_adds_up_at_display(total, small):
    t, p, s = split_display(total, small)
    assert at_display(p + s) == t


@given(money, money, st.lists(money, max_size=6))
def test_plug_closes_bridge_at_display(end, start, parts):
    plug = plug_display(end, start, parts)
    assert abs(at_display(start) + sum(at_display(x) for x in parts) + plug - at_display(end)) < 1e-6
