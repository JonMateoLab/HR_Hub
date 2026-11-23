"""KPI unit + property tests (SYNTHETIC numbers). TRACE: FR-03, FR-04; TDS §5.2, §9 inv. 3-4; K-012, K-013."""

from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.engine.kpis import (
    BASE_MEASURES,
    COLUMN_CURRENCY,
    KPI_SPECS,
    PORTFOLIO_COUNT,
    UNITS,
    canonical_kpi_key,
    compute_kpis,
    undefined_kpis,
)
from app.ingest.schema import load_schema

SYN = dict(  # SYNTHETIC group sums
    Sales=100.0,
    Revenue=200.0,
    **{"Contract CI": 60.0},
    **{"Sales Restated": 110.0},
    **{"Sales Prior Year": 100.0},
    **{"Revenue Restated": 220.0},
    **{"Revenue Prior Year": 200.0},
    **{"Contract CI Plan": 50.0},
    **{"Revenue Plan": 250.0},
    **{"Contract CI Prior Year": 40.0},
    **{"Missing Revenues": 20.0},
    **{"Missing CCI": 5.0},
    **{"Business Development": 12.0},
    **{"BD Plan": 10.0},
    **{"BD Actual restated": 4.0},
)


def test_literal_formulas():
    k = compute_kpis(SYN)
    assert k["CCI%"] == pytest.approx(0.3)
    assert k["B2B"] == pytest.approx(0.5)
    assert k["Sales GILC%"] == pytest.approx(0.10)
    assert k["Rev GILC%"] == pytest.approx(0.10)
    assert k["CCI% Plan"] == pytest.approx(0.2)
    assert k["CCI% B/(W) Plan"] == pytest.approx(0.1)
    assert k["CCI% LFY"] == pytest.approx(0.2)
    assert k["CCI% B/(W) LFY"] == pytest.approx(0.1)
    assert k["Rev Total (Incl. Missing Rev)"] == pytest.approx(220.0)
    assert k["CCI% (incl. Missing Rev)"] == pytest.approx(65 / 220)
    assert k["Rev GILC% (Missing Rev incl)"] == pytest.approx((220 * 220 / 200) / 200 - 1)
    assert k["BD B/(W) Plan"] == pytest.approx(6.0)
    assert k["BD% Rev"] == pytest.approx(0.06)  # BD (k$) / Revenue (k$): ratio of sums, ADR-0032


def test_zero_guards_return_zero_like_excel():
    k = compute_kpis({})
    for key in (
        "CCI%",
        "B2B",
        "BD% Rev",
        "Sales GILC%",
        "Rev GILC%",
        "CCI% Plan",
        "CCI% B/(W) Plan",
        "CCI% LFY",
        "CCI% (incl. Missing Rev)",
        "CTD CCI% LM",
        "EAC CCI% LM",
        "Rev GILC% (Missing Rev incl)",
    ):
        assert k[key] == 0.0, key


def test_rev_gilc_incl_mr_div0_is_none_and_flagged():
    k = compute_kpis({"Revenue": 0.0, "Revenue Prior Year": 50.0, "Revenue Restated": 10.0})
    assert k["Rev GILC% (Missing Rev incl)"] is None
    assert undefined_kpis(k) == ["Rev GILC% (Missing Rev incl)"]


def test_every_kpi_declares_a_valid_unit():
    assert {k.unit for k in KPI_SPECS} <= {"k$", "k€", "ratio", "pp", "count"}
    assert len(UNITS) == len(KPI_SPECS)


def test_never_mix_k_dollar_and_k_euro():
    """TDS §9 inv. 4: additive KPIs read one currency; ratio KPIs only divide same-currency columns."""
    for k in KPI_SPECS:
        for col in k.inputs:
            assert col in COLUMN_CURRENCY, f"{k.key}: {col} has no declared currency"
        if k.unit in ("k$", "k€"):
            cur = {COLUMN_CURRENCY[c] for c in k.inputs}
            assert cur == {k.unit}, f"{k.key} mixes {cur} but declares {k.unit}"
        if k.unit in ("ratio", "pp"):
            assert k.ratio_pairs, f"{k.key} must declare its ratio pairs"
            covered = {c for num, den in k.ratio_pairs for c in (*num, *den)}
            assert covered == set(k.inputs), f"{k.key}: inputs outside declared pairs"
            for num, den in k.ratio_pairs:
                cn = {COLUMN_CURRENCY[c] for c in num}
                cd = {COLUMN_CURRENCY[c] for c in den}
                assert len(cn) == 1 and cn == cd, f"{k.key}: {num}/{den} mixes {cn} and {cd}"


def test_currency_table_matches_book1_columns():
    names = set(load_schema().names)
    for col in BASE_MEASURES:
        assert col in names, col
    assert PORTFOLIO_COUNT not in BASE_MEASURES
    # K-030: restated / prior-year are local-currency k€; Sales/Revenue/CCI are k$
    assert COLUMN_CURRENCY["Revenue Restated"] == COLUMN_CURRENCY["Revenue Prior Year"] == "k€"
    assert COLUMN_CURRENCY["Sales"] == COLUMN_CURRENCY["Revenue"] == COLUMN_CURRENCY["Contract CI"] == "k$"


def test_canonical_key_handles_pivot_names():
    assert canonical_kpi_key("CTD_x000a_Rev") == "CTD Rev"
    assert canonical_kpi_key("Rev GILC% ") == "Rev GILC%"
    assert canonical_kpi_key(" CCI% B/(W) Plan") == "CCI% B/(W) Plan"


# 0 or >= 1e-3: sums below 1e-9 are snapped to 0 on purpose (Excel float residue), see kpis.ZERO_EPS
amount = st.one_of(st.just(0.0), st.floats(min_value=1e-3, max_value=1e6))


@given(a=amount, b=amount, c=amount, d=amount)
def test_ratios_are_on_sums_not_sum_of_ratios(a, b, c, d):
    """K-013: CCI% of the union of two groups = (CCI1+CCI2)/(Rev1+Rev2)."""
    g1 = {"Contract CI": a, "Revenue": b}
    g2 = {"Contract CI": c, "Revenue": d}
    tot = {"Contract CI": a + c, "Revenue": b + d}
    got = compute_kpis(tot)["CCI%"]
    expected = 0.0 if (b + d) == 0 else (a + c) / (b + d)
    assert got == pytest.approx(expected)
    naive = compute_kpis(g1)["CCI%"] + compute_kpis(g2)["CCI%"]
    if b > 0 and d > 0 and abs(a / b - c / d) > 1e-6 and (a + c) > 0:
        # sum of ratios is a different (wrong) number; compare at full float precision: with a tiny
        # denominator the two can differ by only ~1e-12 (hypothesis found a=0, b=0.001, c=1, d=1000)
        assert got != pytest.approx(naive, rel=1e-12, abs=0)


@given(rev=amount, py=amount, rst=amount)
def test_gilc_is_restated_over_py_minus_one(rev, py, rst):
    k = compute_kpis({"Revenue Restated": rst, "Revenue Prior Year": py, "Revenue": rev})
    assert k["Rev GILC%"] == (0.0 if py == 0 else pytest.approx(rst / py - 1))


def test_bd_pct_rev_is_a_ratio_of_sums_never_a_mean_of_ratios():
    a, b = {"Business Development": 10.0, "Revenue": 100.0}, {"Business Development": 0.0, "Revenue": 300.0}
    both = {k: a[k] + b[k] for k in a}
    assert compute_kpis(both, ["BD% Rev"])["BD% Rev"] == pytest.approx(10 / 400)
    assert compute_kpis(both, ["BD% Rev"])["BD% Rev"] != pytest.approx((0.10 + 0.0) / 2)


def test_mix_share_is_a_ratio_of_sums_with_the_excel_guard():
    from app.engine.kpis import mix_share

    assert mix_share({"Revenue": 49.3}, {"Revenue": 100.0}, "Revenue") == pytest.approx(0.493)
    assert mix_share({"Revenue": 5.0}, {}, "Revenue") == 0.0
