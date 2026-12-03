"""The Full Year (ATP variations) table is read from the team's dashboard file: a synthetic page here, the real one under -m data."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.cargable.api import create_app
from app.hcplan import variations
from app.hcplan.source import SourceError
from app.hcplan.store import PlanStore

PAGE = """<html><body>ATP export: October 20, 2026<script>
const N=null;
/* rows */
const FY=[
 ['Alpha', [10,8,2,-1.5], [4,3,1,0.5], [9,8,2,-1.0,-3,100,97], 2.0, [-1,0,-1,0.5,2]],
 ['Beta',  [5,4,1,-2.0],  [2,1,0,1.0],  [5,4,1,-2.0,-1,50,49],  3.0, [0,0,0,0.0,0]],
 ['New',   null, null, [3,1,0,2.0,2,10,12], null, null]
];
const FYT=['Total',[15,12,3,-1.7],[6,4,1,null],[17,13,3,-1.3,-2,160,158],null,[-1,0,-1,0.4,2]];
</script></body></html>"""


def test_the_arrays_are_read_as_data_and_the_gap_is_calculated():
    fy = variations.parse(PAGE, "x.html")
    assert fy.stamp == "October 20, 2026"
    assert [r["group"] for r in fy.rows] == ["Alpha", "Beta"]  # «New» has only a proposal: nothing to show
    a = fy.rows[0]
    assert a["commitment"] == {"hires": 10, "voluntary": 8, "involuntary": 2, "pct_org": -1.5}
    assert "proposal" not in a
    assert a["gap"] == {"hires": -6, "voluntary": -5, "involuntary": -1, "pct_org": 2.0}  # current − commitment


def test_the_totals_are_checked_against_their_rows():
    fy = variations.parse(PAGE, "x.html")
    assert all(c["ok"] for c in fy.checks)
    bad = variations.parse(PAGE.replace("[15,12,3,-1.7]", "[16,12,3,-1.7]"), "x.html")
    assert [c["id"] for c in bad.checks if not c["ok"]] == ["commitment-hires"]
    assert not any("proposal" in c["id"] for c in fy.checks)


def test_a_page_without_the_table_is_refused_with_a_reason():
    with pytest.raises(SourceError, match="no «FY» table"):
        variations.parse("<html></html>", "x.html")
    with pytest.raises(SourceError):
        variations.parse(PAGE.replace("[10,8,2,-1.5]", "[10,8,2]"), "x.html")


def test_the_most_recently_saved_dashboard_is_used(tmp_path):
    (tmp_path / "Dashboard_SPP_Iberia_FY27_old.html").write_text(PAGE.replace("[15,12,3", "[1,1,1"), encoding="utf-8")
    new = tmp_path / "Dashboard_SPP_Iberia_FY27_new.html"
    new.write_text(PAGE, encoding="utf-8")
    assert variations.find_dashboard(tmp_path) == new
    with pytest.raises(SourceError):
        variations.find_dashboard(tmp_path / "nowhere")


def test_the_api_serves_the_table(syn_plan, monkeypatch):
    client = TestClient(create_app(hcplan=PlanStore(plan=syn_plan)))
    monkeypatch.setattr(variations, "load", lambda *a, **k: variations.parse(PAGE, "x.html"))
    body = client.get("/api/hcplan/full-year").json()
    assert "has_proposal" not in body and body["total"]["group"] == "Total" and len(body["rows"]) == 2
    monkeypatch.setattr(variations, "load", lambda *a, **k: (_ for _ in ()).throw(SourceError("none")))
    assert client.get("/api/hcplan/full-year").status_code == 503


@pytest.mark.data
def test_the_real_dashboard_adds_up():
    try:
        fy = variations.load()
    except SourceError as e:
        pytest.skip(f"SKIPPED (not passed): {e}")
    assert fy.rows[0]["group"] == "MU SPP" and fy.total["group"] == "Total"
    assert fy.checks and all(c["ok"] for c in fy.checks), [c for c in fy.checks if not c["ok"]]
