"""REAL-data lane (`pytest -m data`): Book1 + reference PRD from ../sources (confidential, read-only).

If ../sources is missing every test here SKIPS with an explicit reason (never a silent pass).

TRACE: REQ FR-01..FR-04 (TDS §4, §5.4, §9); K-001, K-003..K-005, K-008, K-016, K-017
"""

from __future__ import annotations

import pytest

from app.engine.reconcile import SHEET_ORDER, reconcile
from app.engine.views import build_view, load_view_defs, view_digest, walk
from app.paths import PRD_REF_PATH

pytestmark = pytest.mark.data

# Sheets allowed below 98% and why. The floor still applies (never loosen silently).
KNOWN_BELOW_TARGET = {
    "MM": (90.0, "Book1 and the PRD cache disagree on MM-Cluster for 25 non-'Consumer' rows (K-017)"),
}


def test_book1_shape_manifest_and_k005_totals(real_load):
    m = real_load.manifest
    assert m["rows"] == 13026 and m["columns"] == 95  # K-001
    assert m["rows_by_source"] == {"EAC": 3870, "MMB": 9120, "Missing Revenues": 36}  # K-004
    assert m["period"] == {"quarter": "Q1", "month": "Sep"}  # K-003
    f = real_load.fact
    mmb = f[f["B"] == "MMB"]
    t = {
        "Sales": 31116.94, "Revenue": 68491.32, "Contract CI": 20940.73, "Revenue Plan": 73864.0,
        "Revenue B/(W) Plan": -5372.28, "Revenue B/(W) Plan Operations": -5284.67,
        "Total Backlog": 1098223.89, "Business Development": 3457.42,
    }  # fmt: skip
    for col, expected in t.items():
        tol = 0.5 if col == "Revenue Plan" else 0.05  # K-005 quotes Rev Plan rounded to the unit
        assert float(mmb[col].sum()) == pytest.approx(expected, abs=tol), col
    assert float(f["Missing Revenues"].sum()) == pytest.approx(1253.61, abs=0.05)


def test_dq_numbers_match_the_ledger(real_load):
    dq = real_load.dq
    zero = dq["zero_period_rows"]
    assert zero["Month"]["rows"] == 17 and zero["Quarter"]["rows"] == 17  # K-003
    subcg = next(e for e in dq["empty_dimensions"] if e["dimension"] == "Sub-CG")
    assert subcg["impact_zero"]["Sales Plan"] == pytest.approx(30071, abs=1)  # K-008
    assert subcg["impact_zero"]["Revenue Plan"] == pytest.approx(5809, abs=1)
    fam = {(e["dimension"]) for e in dq["alias_families"]}
    assert {"Industry", "Service Dimension", "MM-Cluster"} <= fam  # K-007
    mm = next(e for e in dq["alias_families"] if e["dimension"] == "MM-Cluster")
    assert any("Consumer " in d["variants"] for d in mm["detail"])
    assert dq["undefined_kpis"]["total_flags"] > 0


def test_invariants_hold_on_every_real_view(real_load):
    """Children sum = parent at every node of the 22 views; ratios are KPI(sums)."""
    from app.engine.kpis import compute_kpis

    defs = load_view_defs()
    for vid, v in defs.items():
        root = build_view(real_load.fact, v, defs=defs)
        for node in walk(root):
            if node.children:
                for m in ("Sales", "Revenue", "Contract CI", "Total Backlog"):
                    s = sum(c.sums[m] for c in node.children)
                    assert s == pytest.approx(node.sums[m], abs=1e-6), (vid, node.path, m)
        keys = list(root.kpis)
        assert root.kpis == compute_kpis(root.sums, keys), vid


def test_grand_total_of_unfiltered_views_equals_mmb_total(real_load):
    defs = load_view_defs()
    f = real_load.fact
    mmb = f[f["B"] == "MMB"]
    for vid in ("sg-ytd", "summary", "evolution", "sg-country-ytd"):
        root = build_view(f, defs[vid], defs=defs)
        assert root.kpis["Sales"] == pytest.approx(float(mmb["Sales"].sum()), abs=0.01), vid
        assert root.kpis["Revenue"] == pytest.approx(float(mmb["Revenue"].sum()), abs=0.01), vid


def test_real_views_are_deterministic(real_load):
    defs = load_view_defs()
    a = view_digest(build_view(real_load.fact, defs["cluster"], defs=defs))
    b = view_digest(build_view(real_load.fact.copy(), defs["cluster"], defs=defs))
    assert a == b


def test_all_twelve_sheets_reconciled(real_report):
    assert [s["sheet"] for s in real_report["sheets"]] == SHEET_ORDER
    for s in real_report["sheets"]:
        assert s["cells_compared"] > 0, s["sheet"]


def test_sub_cg_matches_completely(real_report):
    s = next(x for x in real_report["sheets"] if x["sheet"] == "Sub CG")
    assert s["cells_matched"] == s["cells_compared"] >= 215  # K-016 (spike: 215/215 on 4 more columns)


def test_every_sheet_meets_98_percent_or_is_a_documented_gap(real_report):
    for s in real_report["sheets"]:
        if s["sheet"] in KNOWN_BELOW_TARGET:
            floor, why = KNOWN_BELOW_TARGET[s["sheet"]]
            assert s["pct"] >= floor, f"{s['sheet']} fell below its documented floor ({why})"
        else:
            assert s["pct"] >= 98.0, f"{s['sheet']}: {s['pct']}% < 98%"


def test_every_difference_is_classified(real_report):
    unknown = [
        (s["sheet"], d["view"], d["path"], d["column"])
        for s in real_report["sheets"]
        for d in s["diffs"]
        if d["class"] == "unknown"
    ]
    assert unknown == []


def test_known_k017_reclassification_portugal_vs_consumer(real_report):
    mm = next(x for x in real_report["sheets"] if x["sheet"] == "MM")
    sales = [d for d in mm["diffs"] if d["kpi"] == "Sales" and d["row_kind"] == "subtotal"]
    by_path = {tuple(d["path"]): d for d in sales}
    assert by_path[("PRD-Portugal",)]["delta"] == pytest.approx(174.8, abs=0.05)
    assert by_path[("0",)]["delta"] == pytest.approx(-174.8, abs=0.05)
    assert {d["class"] for d in by_path.values()} == {"reclassification"}
    assert any("Consumer" in n for n in mm["label_differences"])  # "Consumer " is shown as 0


def test_engine_logic_reproduces_mm_and_cluster_when_classification_matches_the_prd(real_repo):
    """Diagnosis: with MM-Cluster / Cluster taken from the PRD's own cache rows both sheets are 100%,
    so the remaining gap is data-version, not engine logic."""
    rep = reconcile(
        real_repo, PRD_REF_PATH, sheets=["MM", "Cluster"], align_cache_fields=["MM-Cluster", "Cluster"]
    )
    for s in rep["sheets"]:
        assert s["cells_matched"] == s["cells_compared"], s["sheet"]
