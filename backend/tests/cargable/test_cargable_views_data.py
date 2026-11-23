"""Views and API on the real Detalle_Cargable (15/11/2026) against the official HTML. Skips if the source is missing."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from app.cargable import views
from app.cargable.api import create_app

pytestmark = pytest.mark.data


def test_summary_matches_html_headline(real_stored):
    s = views.summary(real_stored, "PTD")["total"]
    assert round(s["fte"]) == 9827 and round(s["chg"] * 100, 1) == 85.7
    assert s["var_pp"] == pytest.approx(-0.4) and s["goal_source"] == "official"
    assert s["mon_var_kusd"] == pytest.approx(-194.9, abs=0.06)
    q = views.summary(real_stored, "QTD")["total"]
    assert round(q["chg"] * 100, 1) == 84.5 and q["mon_var_kusd"] == pytest.approx(-3022.3, abs=0.06)


def test_previous_period_matches_the_report_and_flags_estimates(real_stored):
    """HTML: '+0.8pp vs previous period' (PTD) and '-0.5pp vs previous QTD': the source's exact previous values."""
    p = views.summary(real_stored, "PTD")["total"]
    q = views.summary(real_stored, "QTD")["total"]
    assert p["var_prev_pp"] == pytest.approx(0.8) and p["prev_is_estimate"] is False
    assert q["var_prev_pp"] == pytest.approx(-0.5) and q["prev_is_estimate"] is False
    svc = {r["label"]: r for r in views.by_service(real_stored, "PTD")["rows"]}
    assert svc["Digital Core"]["prev_is_estimate"] is False
    assert svc["Digital Core"]["var_prev_pp"] == pytest.approx(0.3)  # HTML: Digital Core +0.3pp vs previous
    assert svc["Industry and Enterprise"]["var_prev_pp"] == pytest.approx(0.6)  # HTML: +0.6pp
    assert all(r["prev_is_estimate"] for r in views.by_level(real_stored, "PTD")["rows"])
    unit = views.tree(real_stored, "PTD", "Digital Core")["children"][0]
    assert unit["prev_is_estimate"] is True  # deeper than a service: estimate, and labelled as such


DIMS = ["country", "mgmt_level", "job_family", "industry"]


@pytest.mark.parametrize("dim", DIMS)
def test_every_dimension_adds_up_to_iberia(real_stored, dim):
    for period in ("PTD", "QTD"):
        v = views.by_dimension(real_stored, period, dim)
        for k in ("fte", "chg_hrs", "mon_var_kusd"):
            assert sum(r[k] or 0 for r in v["rows"]) == pytest.approx(v["node"][k], abs=1e-6), (dim, period, k)
        assert {r["goal_source"] for r in v["rows"]} <= {"dynamic", "none"}  # no official target below service level


def test_country_view_matches_html(real_stored):
    rows = {r["label"]: r for r in views.by_dimension(real_stored, "PTD", "country")["rows"]}
    assert {k: round(r["fte"]) for k, r in rows.items()} == {"Spain": 8831, "Portugal": 970, "Andorra": 26}
    assert round(rows["Spain"]["chg"] * 100, 1) == 85.4 and round(rows["Portugal"]["chg"] * 100, 1) == 87.7


def test_industry_and_job_family_are_complete(real_stored):
    ind = {r["label"]: r for r in views.by_dimension(real_stored, "PTD", "industry")["rows"]}
    assert ind["Not Assigned"]["fte"] == pytest.approx(584, abs=1.0)  # the report-pending classification
    assert views.NO_DATA not in ind  # the full-detail file fills industry for every FTE
    jf = views.by_dimension(real_stored, "PTD", "job_family")
    assert len(jf["rows"]) >= 20 and jf["rows"][0]["label"] == "Software Engineering"
    nodata = [r for r in jf["rows"] if r["label"] == views.NO_DATA]
    assert sum(r["fte"] for r in nodata) < 0.002 * jf["node"]["fte"]  # job family is 99.9 % complete


def test_dimension_inside_a_service(real_stored):
    v = views.by_dimension(real_stored, "PTD", "industry", "Digital Core")
    assert v["node"]["fte"] == pytest.approx(4331.4566, abs=1e-3) and v["node"]["goal_source"] == "official"
    assert sum(r["fte"] for r in v["rows"]) == pytest.approx(v["node"]["fte"], abs=1e-6)


def test_service_view_matches_html_rows(real_stored):
    rows = {r["label"]: r for r in views.by_service(real_stored, "PTD")["rows"]}
    assert rows["Finance"]["var_pp"] == pytest.approx(-4.4) and rows["Finance"]["goal_source"] == "official"
    assert rows["Song"]["var_pp"] == pytest.approx(-1.0)
    assert rows["Cybersecurity"]["var_pp"] == pytest.approx(4.0)
    assert sum(r["fte"] for r in rows.values()) == pytest.approx(9826.966, abs=1e-3)  # incl. the 2 FTE of the GCC


def test_bridge_total_is_the_monetized_headline(real_stored):
    b = views.bridge(real_stored, "PTD")
    assert b["total_kusd"] == pytest.approx(-194.913, abs=1e-3)
    assert b["rows"][0]["label"] == "Industry and Enterprise"  # largest drag in the HTML (-122.6K)


def test_whole_tree_is_additive(real_stored):
    """Walk every node of the organisation: children always add up to the parent (FTE, hours, monetized)."""
    checked = 0
    stack = [""]
    while stack:
        t = views.tree(real_stored, "PTD", stack.pop())
        n = t["node"]
        # units with no data at all come back as null (not 0): they count as 0 when adding up
        for k in ("fte", "chg_hrs", "mon_var_kusd"):
            assert sum(c[k] or 0 for c in t["children"]) == pytest.approx(n[k] or 0, abs=1e-6), (t["path"], k)
        checked += 1
        stack.extend(c["path"] for c in t["children"] if c["has_children"])
    assert checked > 100


def test_keepler_is_reachable_by_drilling(real_stored):
    t = views.tree(real_stored, "PTD", "Digital Core > AI and Data")
    keepler = next(c for c in t["children"] if c["label"] == "Keepler")
    assert round(keepler["fte"], 1) == 215.8 and round(keepler["mon_var_kusd"], 1) == -100.4
    assert keepler["goal_source"] == "dynamic"


def test_api_serves_strict_json_for_every_view(real_repo):
    c = TestClient(create_app(real_repo))
    for p in ("PTD", "QTD"):
        for path in ("summary", "views/service", "views/level", "views/service-level", "bridge", "tree"):
            r = c.get(f"/api/cargable/{path}", params={"period": p})
            assert r.status_code == 200, (path, p, r.text[:200])
            json.loads(r.text, parse_constant=lambda k: pytest.fail(f"non-strict JSON constant {k}"))
    assert c.get("/api/cargable/quality").json()["dq"]["summary"]["fail"] == 0
