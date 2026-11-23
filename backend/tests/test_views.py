"""View engine: unit + property tests on SYNTHETIC frames. TRACE: FR-03, FR-12; TDS §5.3, §9 inv. 1-3, 5."""

from __future__ import annotations

import pandas as pd
import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from app.engine.kpis import BASE_MEASURES, compute_kpis
from app.engine.views import ColumnDef, FilterDef, SortDef, ViewDef, build_view, view_digest, walk
from app.ingest.pipeline import build_load
from tests.synthetic import base_row, make_raw_book1, synthetic_rows

COLS = [ColumnDef(header="Sales", kpi="Sales"), ColumnDef(header="Revenue", kpi="Revenue"),
        ColumnDef(header="CCI%", kpi="CCI%"), ColumnDef(header="B2B", kpi="B2B")]  # fmt: skip


def fact_of(rows: list[dict]) -> pd.DataFrame:
    return build_load(make_raw_book1(rows), "00" * 32, "synthetic.xlsx").fact


def view(rows=("Sub-CG", "Master Client Level 1 Name"), **kw) -> ViewDef:
    return ViewDef(id="t", sheet="T", rows=list(rows), columns=COLS, **kw)


def test_groupby_keeps_zero_and_blank_as_categories():
    f = fact_of([
        base_row(**{"Sub-CG": 0, "Sales": 1.0}),
        base_row(**{"Sub-CG": None, "Sales": 2.0}),
        base_row(**{"Sub-CG": "AAA", "Sales": 4.0}),
    ])  # fmt: skip
    root = build_view(f, view(rows=("Sub-CG",)))
    got = {c.label: c.kpis["Sales"] for c in root.children}
    assert got == {"0": 1.0, None: 2.0, "AAA": 4.0}
    assert root.kpis["Sales"] == 7.0


def test_raw_match_is_case_insensitive_and_keeps_trailing_space():
    f = fact_of([
        base_row(**{"Service Dimension": "OPERATIONS", "Sales": 1.0}),
        base_row(**{"Service Dimension": "Operations", "Sales": 2.0}),
    ])  # fmt: skip
    sd = build_view(f, view(rows=("Service Dimension",)))
    assert {c.label.casefold(): c.kpis["Sales"] for c in sd.children if c.label} == {"operations": 3.0}
    f = fact_of([
        base_row(**{"Segment": "MM-PRD", "MM-Cluster": "Consumer ", "Sales": 4.0}),
        base_row(**{"Segment": "MM-PRD", "MM-Cluster": "Consumer", "Sales": 8.0}),
    ])  # fmt: skip
    # MM-Cluster only with Segment = MM-PRD (K-059): enforced by the semantic compiler
    mm = build_view(f, view(rows=("MM-Cluster",), filters={"Segment": FilterDef(include=["MM-PRD"])}))
    labels = {c.label: c.kpis["Sales"] for c in mm.children}
    assert labels["Consumer "] == 4.0 and labels["Consumer"] == 8.0  # raw labels, as in Excel


def test_filters_include_exclude_and_blank():
    f = fact_of([
        base_row(**{"G Bucket": None, "Sales": 1.0}),
        base_row(**{"G Bucket": "G1", "Sales": 2.0}),
        base_row(**{"G Bucket": "G2", "Sales": 4.0}),
    ])  # fmt: skip
    v = view(rows=("G Bucket",), filters={"G Bucket": FilterDef(exclude=[None])})
    assert build_view(f, v).kpis["Sales"] == 6.0
    v = view(rows=("G Bucket",), filters={"G Bucket": FilterDef(include=["g2"])})
    assert build_view(f, v).kpis["Sales"] == 4.0
    v = view(rows=("G Bucket",), hidden_row_items={"G Bucket": ["G1"]})
    assert build_view(f, v).kpis["Sales"] == 5.0
    v = view(rows=("G Bucket",))
    assert build_view(f, v, global_filters={"G Bucket": FilterDef(include=[None, "G1"])}).kpis["Sales"] == 3.0


def test_sort_by_kpi_descending_then_label():
    f = fact_of([base_row(**{"Sub-CG": c, "Sales": s}) for c, s in [("A", 1.0), ("B", 3.0), ("C", 2.0)]])
    v = view(rows=("Sub-CG",), sort=[SortDef(by="Sales", order="descending")])
    assert [c.label for c in build_view(f, v).children] == ["B", "C", "A"]


def test_ratios_are_computed_on_group_sums():
    f = fact_of([
        base_row(**{"Sub-CG": "A", "Revenue": 100.0, "Contract CI": 50.0}),
        base_row(**{"Sub-CG": "A", "Revenue": 300.0, "Contract CI": 30.0}),
    ])  # fmt: skip
    node = build_view(f, view(rows=("Sub-CG",))).children[0]
    assert node.kpis["CCI%"] == pytest.approx(80 / 400)  # not (0.5 + 0.1) / 2 or 0.6


def test_summary_alias_needs_definitions_and_resolves():
    f = fact_of([base_row(**{"Sales": 5.0})])
    sg = ViewDef(id="sg-ytd", sheet="SG", rows=["Service Dimension"], columns=COLS)
    alias = ViewDef(id="summary", sheet="Summary", source_view="sg-ytd")
    with pytest.raises(ValueError):
        build_view(f, alias)
    assert build_view(f, alias, defs={"sg-ytd": sg}).kpis["Sales"] == 5.0


# ---------------------------------------------------------------- property tests
LABELS = st.sampled_from(["A", "B", "b", "C ", "0", None])
row_st = st.fixed_dictionaries({
    "Sub-CG": LABELS, "Sub-Ind": LABELS, "Master Client Level 1 Name": LABELS,
    "Sales": st.floats(-1e4, 1e4, allow_nan=False), "Revenue": st.floats(0, 1e4, allow_nan=False),
    "Contract CI": st.floats(-1e3, 1e3, allow_nan=False),
    "Revenue Prior Year": st.sampled_from([0.0, 10.0, 250.5]),
})  # fmt: skip
PROP = settings(max_examples=25, deadline=None, suppress_health_check=[HealthCheck.too_slow])


@PROP
@given(rows=st.lists(row_st, min_size=1, max_size=40))
def test_children_sum_equals_parent_and_grand_total_equals_fact(rows):
    """TDS §9 inv. 1 and 2."""
    f = fact_of([base_row(**r) for r in rows])
    v = view(rows=("Sub-CG", "Sub-Ind", "Master Client Level 1 Name"))
    root = build_view(f, v)
    for node in walk(root):
        if node.children:
            for m in ("Sales", "Revenue", "Contract CI"):
                assert sum(c.sums[m] for c in node.children) == pytest.approx(node.sums[m], abs=1e-6)
    for m in BASE_MEASURES:
        assert root.sums[m] == pytest.approx(float(f[m].sum()), abs=1e-6)


@PROP
@given(rows=st.lists(row_st, min_size=1, max_size=40))
def test_every_node_kpi_is_compute_kpis_of_its_own_sums(rows):
    """TDS §9 inv. 3: ratios on sums at every level, never aggregated from children's ratios."""
    f = fact_of([base_row(**r) for r in rows])
    root = build_view(f, view(rows=("Sub-CG", "Sub-Ind")))
    for node in walk(root):
        assert node.kpis == compute_kpis(node.sums, ["Sales", "Revenue", "CCI%", "B2B"])


@PROP
@given(rows=st.lists(row_st, min_size=1, max_size=30))
def test_determinism_same_input_same_digest(rows):
    """TDS §9 inv. 5."""
    f = fact_of([base_row(**r) for r in rows])
    v = view(rows=("Sub-CG", "Sub-Ind"))
    assert view_digest(build_view(f, v)) == view_digest(build_view(f.copy(), v))


def test_grand_total_equals_mmb_total_of_book1_synthetic():
    rows = synthetic_rows()
    f = fact_of(rows)
    mmb = f[f["B"] == "MMB"]
    root = build_view(f, view(rows=("Sub-CG",)))
    assert root.kpis["Sales"] == pytest.approx(float(mmb["Sales"].sum()))
    assert root.kpis["Revenue"] == pytest.approx(float(mmb["Revenue"].sum()))
