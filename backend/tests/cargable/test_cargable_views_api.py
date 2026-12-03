"""Repository, views and API on the synthetic pivot (no confidential data)."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from app.cargable import views
from app.cargable.api import create_app
from app.cargable.repo import CargableRepository, RepositoryError


def strict(obj) -> None:
    json.dumps(obj, allow_nan=False)  # raises on NaN / inf


# ---------- repository
def test_repository_roundtrip_and_current(syn_repo):
    assert syn_repo.list_loads() == ["0" * 12]
    assert syn_repo.current_load_id() == "0" * 12
    s = syn_repo.get()
    assert len(s.fact) == 10 and len(s.goals) == 4 and s.manifest["rows_fact"] == 10
    assert s.dq["summary"]["fail"] == 0


def test_repository_without_loads_fails_clearly(tmp_path):
    with pytest.raises(RepositoryError, match="No load available"):
        CargableRepository(tmp_path / "empty").get()
    assert CargableRepository(tmp_path / "empty").current_load_id() is None


# ---------- views
def test_summary_total_and_goal(syn):
    s = views.summary(syn, "PTD")
    t = s["total"]
    assert t["chg"] == pytest.approx(1550 / 1900) and t["fte"] == pytest.approx(19)
    assert t["goal_source"] == "official" and t["goal"] == pytest.approx(0.86)
    assert t["var_pp"] == pytest.approx(-4.4)  # 81.6 - 86.0, the report's convention
    assert t["var_pp_exact"] == pytest.approx((1550 / 1900 - 0.86) * 100)
    assert s["as_of"] == "2026-11-15"
    strict(s)


def test_every_view_is_strict_json(syn):
    for p in views.PERIODS:
        for v in (views.summary(syn, p), views.by_service(syn, p), views.by_level(syn, p), views.service_by_level(syn, p),
                  views.bridge(syn, p), views.tree(syn, p), views.tree(syn, p, "A"), views.tree(syn, p, "A > Y")):
            strict(v)
    strict(views.quality(syn))


def test_service_and_level_views_add_up(syn):
    for fn in (views.by_service, views.by_level):
        v = fn(syn, "PTD")
        assert sum(r["fte"] for r in v["rows"]) == pytest.approx(19)
        assert sum(r["mon_var_kusd"] for r in v["rows"]) == pytest.approx(-3.6)
        assert sum(r["fte_share"] for r in v["rows"]) == pytest.approx(1.0)


def test_service_view_marks_goal_source(syn):
    (a,) = views.by_service(syn, "PTD")["rows"]
    assert a["label"] == "A" and a["goal_source"] == "official" and a["goal"] == pytest.approx(0.85)
    lv = {r["label"]: r for r in views.by_level(syn, "PTD")["rows"]}
    assert {r["goal_source"] for r in lv.values()} == {"dynamic"}


def test_service_by_level_matrix(syn):
    rows = views.service_by_level(syn, "PTD")["rows"]
    assert {(r["l3"], r["level"]) for r in rows} == {("A", "Analyst"), ("A", "Manager"), ("A", "Leadership")}
    assert sum(r["fte"] for r in rows) == pytest.approx(19)


def test_tree_children_add_up_to_node(syn):
    for path in (None, "A", "A > X", "A > Y"):
        t = views.tree(syn, "PTD", path)
        assert sum(c["fte"] for c in t["children"]) == pytest.approx(t["node"]["fte"])
        assert sum(c["mon_var_kusd"] for c in t["children"]) == pytest.approx(t["node"]["mon_var_kusd"])
        assert sum(c["chg_hrs"] for c in t["children"]) == pytest.approx(t["node"]["chg_hrs"])


def test_tree_navigation_and_direct_rows(syn):
    root = views.tree(syn, "PTD")
    assert [c["label"] for c in root["children"]] == ["A"] and root["children"][0]["has_children"] is True
    a = views.tree(syn, "PTD", "A")
    assert {c["label"]: c["fte"] for c in a["children"]} == {"X": 17, "Y": 2}
    x = views.tree(syn, "PTD", "A > X")  # no deeper units: everyone is attached to the node itself
    assert [c["label"] for c in x["children"]] == [views.DIRECT] and x["children"][0]["direct"] is True


def test_tree_goal_scope_official_only_on_total_and_service(syn):
    assert views.tree(syn, "PTD")["node"]["goal_source"] == "official"
    assert views.tree(syn, "PTD", "A")["node"]["goal_source"] == "official"
    assert views.tree(syn, "PTD", "A > X")["node"]["goal_source"] == "dynamic"
    assert views.tree(syn, "PTD", "A > Y")["node"]["goal_source"] == "none"
    assert views.tree(syn, "PTD", "A > Y")["node"]["var_pp"] is None  # "Sin objetivo", never invented


def test_unknown_node_and_period(syn):
    with pytest.raises(views.UnknownNode):
        views.tree(syn, "PTD", "A > Nope")
    with pytest.raises(ValueError):
        views.summary(syn, "MTD")  # YTD ya es un periodo de pantalla (ADR-0052); MTD no existe en ninguna parte


def test_bridge_sums_to_total_and_orders_worst_first(syn):
    b = views.bridge(syn, "QTD")
    assert b["total_kusd"] == pytest.approx(-3.6 * 3)
    assert sum(r["mon_var_kusd"] for r in b["rows"]) == pytest.approx(b["total_kusd"])
    assert [r["mon_var_kusd"] for r in b["rows"]] == sorted(r["mon_var_kusd"] for r in b["rows"])


# ---------- API
@pytest.fixture()
def client(syn_repo):
    return TestClient(create_app(syn_repo))


def test_api_health_and_summary(client):
    assert client.get("/api/cargable/health").json() == {"status": "ok", "current_load": "0" * 12, "loads": ["0" * 12]}
    r = client.get("/api/cargable/summary", params={"period": "QTD"})
    assert r.status_code == 200 and r.json()["period"] == "QTD"
    assert r.json()["total"]["mon_var_kusd"] == pytest.approx(-10.8)


@pytest.mark.parametrize("path", ["views/service", "views/level", "views/service-level", "bridge", "tree", "quality"])
def test_api_endpoints_ok(client, path):
    r = client.get(f"/api/cargable/{path}")
    assert r.status_code == 200, r.text
    json.loads(r.text, parse_constant=lambda c: pytest.fail(f"non-strict JSON constant {c}"))


def test_api_tree_path_and_404(client):
    ok = client.get("/api/cargable/tree", params={"path": "A > X", "period": "PTD"})
    assert ok.status_code == 200 and ok.json()["path"] == "A > X"
    assert client.get("/api/cargable/tree", params={"path": "A > Nope"}).status_code == 404


def test_api_rejects_bad_period_and_is_read_only(client):
    assert client.get("/api/cargable/summary", params={"period": "YTD"}).status_code == 422
    assert client.post("/api/cargable/summary").status_code == 405
    assert client.get("/api/cargable/summary", params={"load_id": "nope"}).status_code == 404


def test_api_without_loads_is_404(tmp_path):
    c = TestClient(create_app(CargableRepository(tmp_path / "empty")))
    assert c.get("/api/cargable/summary").status_code == 404
    assert c.get("/api/cargable/health").json()["current_load"] is None
