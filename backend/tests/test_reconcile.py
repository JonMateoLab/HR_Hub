"""Reconciliation logic on SYNTHETIC grids (a fake pivot sheet built from the engine's own tree).

TRACE: REQ FR-04 (TDS §5.4); K-017
"""

from __future__ import annotations

import pytest

from app.engine.reconcile import (
    AMOUNT_TOL,
    RATIO_TOL,
    SheetResult,
    classify,
    compare_view,
    render_markdown,
)
from app.engine.views import ColumnDef, ViewDef, build_view
from tests.synthetic import base_row
from tests.test_views import fact_of

COLS = [
    ColumnDef(header="Sales", kpi="Sales"),
    ColumnDef(header="Revenue", kpi="Revenue"),
    ColumnDef(header="CCI%", kpi="CCI%"),
    ColumnDef(header="Rev GILC% (Missing Rev incl)", kpi="Rev GILC% (Missing Rev incl)"),
]
VIEW = ViewDef(
    id="t", sheet="T", rows=["Sub-CG", "Master Client Level 1 Name"], row_captions=["Sub-CG", "Master Client"],
    columns=COLS,
)  # fmt: skip


def frame():
    return fact_of([
        base_row(**{"Sub-CG": "A", "Master Client Level 1 Name": "X", "Sales": 10.0, "Revenue": 100.0, "Contract CI": 30.0}),
        base_row(**{"Sub-CG": "A", "Master Client Level 1 Name": "Y", "Sales": 20.0, "Revenue": 50.0, "Contract CI": 5.0}),
        base_row(**{"Sub-CG": "B", "Master Client Level 1 Name": "Z", "Sales": 30.0, "Revenue": 0.0, "Revenue Prior Year": 9.0}),
    ])  # fmt: skip


def grid_for(root, overrides=None, label_case=str):
    """Tabular pivot layout: header, fill-down outer labels, 'A Total' subtotal rows, Grand Total."""
    ov = overrides or {}
    hdr = [" Sub-CG", "Master Client", " Sales", "Revenue ", "CCI%", "Rev GILC% (Missing Rev incl)"]
    hdr[0] = "Sub-CG"
    g = [["Values"], hdr]

    def vals(node, path):
        out = []
        for k in ("Sales", "Revenue", "CCI%", "Rev GILC% (Missing Rev incl)"):
            v = node.kpis[k]
            v = ov.get((path, k), v)
            out.append("#DIV/0!" if v is None else v)
        return out

    for parent in root.children:
        for i, child in enumerate(parent.children):
            g.append([label_case(parent.label) if i == 0 else None, child.label, *vals(child, child.path)])
        g.append([f"{label_case(parent.label)} Total", None, *vals(parent, parent.path)])
    g.append(["Grand Total", None, *vals(root, ())])
    g.append(["TOW Mix", None, 0.5, 0.5])  # rows after the grand total are ignored
    return g


def run(grid, view=VIEW):
    f = frame()
    root = build_view(f, view)
    res = SheetResult("T")
    compare_view(view, root, grid, res)
    classify(res)
    return res, root


def test_exact_grid_matches_fully_with_div0_flag():
    root = build_view(frame(), VIEW)
    assert root.children[1].kpis["Rev GILC% (Missing Rev incl)"] is None  # B: Revenue 0, PY 9 -> #DIV/0!
    res, _ = run(grid_for(root))
    assert res.cells == res.matched and res.cells > 0 and not res.diffs
    assert res.div0_flags >= 1  # '#DIV/0!' in Excel <-> None in the engine = match + DQ flag
    assert res.rows_compared == 6  # 3 leaves + 2 subtotals + grand total (header and mix rows excluded)


def test_div0_in_excel_but_number_in_engine_is_a_diff():
    root = build_view(frame(), VIEW)
    g = grid_for(root, {((None,), "x"): 0})  # no-op override
    g[2][5] = "#DIV/0!"  # first leaf: the engine has a number there
    res, _ = run(g)
    assert len(res.diffs) == 1 and res.diffs[0].note == "#DIV/0!"


def test_tolerances_are_not_loosened():
    root = build_view(frame(), VIEW)
    ok, _ = run(grid_for(root, {(("A", "X"), "Sales"): 10.0 + AMOUNT_TOL * 0.8,
                                (("A", "X"), "CCI%"): 0.3 + RATIO_TOL * 0.8}))  # fmt: skip
    assert not ok.diffs
    bad, _ = run(grid_for(root, {(("A", "X"), "Sales"): 10.0 + AMOUNT_TOL * 1.5,
                                 (("A", "X"), "CCI%"): 0.3 + RATIO_TOL * 1.5}))  # fmt: skip
    assert {d.kpi for d in bad.diffs} == {"Sales", "CCI%"}
    assert all(d.cls == "unknown" for d in bad.diffs if d.kpi == "CCI%")


def test_reclassification_between_siblings_is_classified():
    root = build_view(frame(), VIEW)
    res, _ = run(grid_for(root, {(("A", "X"), "Sales"): 10.0 + 7.5, (("A", "Y"), "Sales"): 20.0 - 7.5}))
    sales = [d for d in res.diffs if d.kpi == "Sales"]
    assert len(sales) == 2 and {d.cls for d in sales} == {"reclassification"}
    # the subtotal "A Total" is unchanged because the move happens inside A
    assert all(len(d.path) == 2 for d in sales)


def test_unexplained_difference_stays_unknown():
    root = build_view(frame(), VIEW)
    res, _ = run(grid_for(root, {(("A", "X"), "Sales"): 999.0}))
    assert [d.cls for d in res.diffs if d.kpi == "Sales" and len(d.path) == 2] == ["unknown"]


def test_case_variants_are_label_notes_not_diffs():
    root = build_view(frame(), VIEW)
    res, _ = run(grid_for(root, label_case=str.lower))
    assert not res.diffs and res.cells == res.matched
    assert any("(case)" in n for n in res.label_notes)


def test_row_missing_in_sheet_is_reported():
    root = build_view(frame(), VIEW)
    g = [r for r in grid_for(root) if len(r) < 2 or r[1] != "Y"]  # drop client Y but keep its sibling X shown
    res, _ = run(g)
    assert any(d.row_kind == "missing-in-sheet" and d.path == ("A", "Y") for d in res.diffs)


def test_markdown_report_lists_every_sheet():
    from app.engine.reconcile import _to_report

    root = build_view(frame(), VIEW)
    res, _ = run(grid_for(root))
    rep = _to_report(
        {"T": res}, {"load_id": "x", "period": {}, "rows": 1}, __import__("pathlib").Path("prd.xlsx")
    )
    md = render_markdown(rep)
    assert "| T |" in md and "100.00" in md
    assert rep["total"]["pct"] == pytest.approx(100.0)
