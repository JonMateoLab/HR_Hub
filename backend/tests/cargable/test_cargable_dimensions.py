"""Views by country / management level / job family / industry on the synthetic pivot."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from app.cargable import views
from app.cargable.api import create_app

DIMS = ["country", "mgmt_level", "job_family", "industry"]


def by_label(v):
    return {r["label"]: r for r in v["rows"]}


def test_country_view_groups_and_marks_missing_detail(syn):
    v = views.by_dimension(syn, "PTD", "country")
    rows = by_label(v)
    assert set(rows) == {"Spain", "Portugal", views.NO_DATA}
    assert rows["Spain"]["fte"] == 1 and rows["Portugal"]["fte"] == 1 and rows[views.NO_DATA]["fte"] == 17
    assert rows["Spain"]["chg"] == pytest.approx(0.5) and rows["Spain"]["goal"] == pytest.approx(0.6)
    assert rows["Spain"]["var_pp"] == pytest.approx(-10.0) and rows["Spain"]["goal_source"] == "dynamic"
    assert v["dimension"] == "country" and v["dimension_label"] == "Country"


@pytest.mark.parametrize("dim", DIMS)
@pytest.mark.parametrize("period", ["PTD", "QTD"])
def test_rows_always_add_up_to_the_node(syn, dim, period):
    v = views.by_dimension(syn, period, dim)
    assert sum(r["fte"] for r in v["rows"]) == pytest.approx(v["node"]["fte"])
    assert sum(r["mon_var_kusd"] for r in v["rows"]) == pytest.approx(v["node"]["mon_var_kusd"])
    assert sum(r["chg_hrs"] for r in v["rows"]) == pytest.approx(v["node"]["chg_hrs"])
    assert sum(r["fte_share"] for r in v["rows"]) == pytest.approx(1.0)
    json.dumps(v, allow_nan=False)


def test_other_dimensions(syn):
    assert by_label(views.by_dimension(syn, "PTD", "job_family"))["Consulting"]["fte"] == 2
    assert by_label(views.by_dimension(syn, "PTD", "industry"))["Products"]["fte"] == 2
    assert by_label(views.by_dimension(syn, "PTD", "mgmt_level"))["Managing Director"]["fte"] == 2


def test_no_official_target_for_these_cuts_only_dynamic_or_none(syn):
    for dim in DIMS:
        for r in views.by_dimension(syn, "PTD", dim)["rows"]:
            assert r["goal_source"] in {"dynamic", "none"}  # official targets exist only on services and the root
    # the node itself keeps its official target when it is a service: only the rows underneath are dynamic
    v = views.by_dimension(syn, "PTD", "country", "A")
    assert v["node"]["goal_source"] == "official"
    assert {r["goal_source"] for r in v["rows"]} <= {"dynamic", "none"}


def test_node_filter_and_missing_goal(syn):
    v = views.by_dimension(syn, "PTD", "country", "A > Y")
    assert [r["label"] for r in v["rows"]] == [views.NO_DATA] and v["node"]["fte"] == 2
    assert v["rows"][0]["goal_source"] == "none" and v["rows"][0]["var_pp"] is None  # "Sin objetivo", never invented
    assert v["path"] == "A > Y"


def test_invalid_dimension_and_unknown_node(syn):
    with pytest.raises(ValueError, match="dim must be one of"):
        views.by_dimension(syn, "PTD", "galaxy")
    with pytest.raises(views.UnknownNode):
        views.by_dimension(syn, "PTD", "country", "A > Nope")
    with pytest.raises(ValueError):
        views.by_dimension(syn, "YTD", "country")


def test_tree_still_works_after_the_subtree_refactor(syn):
    t = views.tree(syn, "PTD", "A")
    assert {c["label"]: c["fte"] for c in t["children"]} == {"X": 17, "Y": 2} and t["node"]["goal_source"] == "official"
    assert views.tree(syn, "PTD", "A > X")["node"]["goal_source"] == "dynamic"


def test_api_dimension_endpoint(syn_repo):
    c = TestClient(create_app(syn_repo))
    r = c.get("/api/cargable/views/dimension", params={"dim": "country", "period": "QTD"})
    assert r.status_code == 200 and r.json()["dimension"] == "country"
    json.loads(r.text, parse_constant=lambda k: pytest.fail(f"non-strict JSON constant {k}"))
    assert c.get("/api/cargable/views/dimension", params={"dim": "A > X"}).status_code == 422
    assert c.get("/api/cargable/views/dimension").status_code == 422  # dim is required
    assert c.get("/api/cargable/views/dimension", params={"dim": "country", "path": "Nope"}).status_code == 404
    assert c.get("/api/cargable/views/dimension", params={"dim": "industry", "path": "A > X"}).status_code == 200
