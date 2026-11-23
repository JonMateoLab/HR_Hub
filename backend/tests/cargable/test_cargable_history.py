"""Cuts, history and 'previous period' on synthetic pivots (no confidential data)."""

from __future__ import annotations

import json
import os

import pytest
from fastapi.testclient import TestClient

from app.cargable import views
from app.cargable.api import create_app
from app.cargable.ingest import build_load
from app.cargable.kpis import display_var_pp
from app.cargable.paths import find_detalle, find_detalles
from app.cargable.repo import CargableRepository, RepositoryError
from tests.cargable.synthetic_detalle import make_raw


# ---------- cut discovery
def test_cuts_are_ordered_by_the_date_in_the_name_not_by_modification_time(tmp_path):
    names = ["Detalle_Cargable_261030.xlsx", "Detalle_Cargable_260915.xlsx", "Detalle_Cargable_261115.xlsx",
             "Detalle_Cargable_260930.xlsx"]
    for i, n in enumerate(names):  # modification times in the OPPOSITE order of the dates
        p = tmp_path / n
        p.write_bytes(b"x")
        os.utime(p, (1_000_000 - i * 100, 1_000_000 - i * 100))
    (tmp_path / "~$Detalle_Cargable_261201.xlsx").write_bytes(b"lock")  # Excel lock file
    (tmp_path / "Detalle_Cargable_sin_fecha.xlsx").write_bytes(b"x")
    (tmp_path / "Datos_Country_PTD.xlsx").write_bytes(b"x")
    found = [p.name for p in find_detalles(tmp_path)]
    assert found == ["Detalle_Cargable_260915.xlsx", "Detalle_Cargable_260930.xlsx", "Detalle_Cargable_261030.xlsx",
                     "Detalle_Cargable_261115.xlsx"]
    assert find_detalle(tmp_path).name == "Detalle_Cargable_261115.xlsx"


def test_detalle_env_override(tmp_path, monkeypatch):
    monkeypatch.setenv("CARGABLE_DETALLE_PATH", str(tmp_path / "mine.xlsx"))
    assert find_detalle(tmp_path).name == "mine.xlsx"


# ---------- repository with several cuts
def test_current_is_the_latest_cut_whatever_the_save_order(syn_two_cuts):
    cuts = syn_two_cuts.cuts()
    assert [c["as_of"] for c in cuts] == ["2026-10-31", "2026-11-15"]  # saved the other way round
    assert syn_two_cuts.current_load_id() == "a" * 12  # the 15/11 cut, saved FIRST
    assert syn_two_cuts.get().manifest["as_of"] == ["2026-11-15"]
    assert syn_two_cuts.get(as_of="2026-10-31").load_id == "b" * 12
    assert [s.load_id for s in syn_two_cuts.get_all()] == ["b" * 12, "a" * 12]


def test_unknown_cut_fails_clearly(syn_two_cuts):
    with pytest.raises(RepositoryError, match="No cut with as_of=2026-01-01"):
        syn_two_cuts.get(as_of="2026-01-01")


# ---------- previous period
def test_previous_period_estimate_is_hours_weighted(syn):
    t = views.summary(syn, "PTD")["total"]
    assert t["prev_chg"] == pytest.approx(1505 / 1900)  # (.85*1000 + .75*500 + .5*100 + .5*100 + .9*200) / 1900
    assert t["var_prev_pp_exact"] == pytest.approx((1550 / 1900 - 1505 / 1900) * 100)
    assert t["var_prev_pp"] == pytest.approx(float(display_var_pp(1550 / 1900, 1505 / 1900)))  # report convention


# ---------- evolution
def test_evolution_orders_by_date_and_links_each_cut_to_the_previous_one(syn_two_cuts):
    ev = views.evolution(syn_two_cuts.get_all(), "PTD")
    assert ev["cuts"] == ["2026-10-31", "2026-11-15"]
    old, new = ev["points"]
    assert old["chg"] == pytest.approx(0.9 * 1550 / 1900) and old["prev_cut_chg"] is None
    assert old["var_vs_prev_cut_pp"] is None
    assert new["chg"] == pytest.approx(1550 / 1900) and new["prev_cut_chg"] == pytest.approx(old["chg"])
    assert new["var_vs_prev_cut_pp"] == pytest.approx(float(display_var_pp(1550 / 1900, 0.9 * 1550 / 1900)))
    assert new["goal_source"] == "official" and new["fte"] == pytest.approx(19)
    json.dumps(ev, allow_nan=False)


def test_evolution_has_one_series_per_service(syn_two_cuts):
    ev = views.evolution(syn_two_cuts.get_all(), "QTD")
    assert set(ev["services"]) == {"A"}
    a = ev["services"]["A"]
    assert [p["as_of"] for p in a] == ["2026-10-31", "2026-11-15"]
    assert a[0]["prev_cut_chg"] is None and a[1]["prev_cut_chg"] == pytest.approx(a[0]["chg"])


def test_evolution_needs_at_least_one_cut():
    with pytest.raises(views.UnknownNode):
        views.evolution([], "PTD")


# ---------- API
@pytest.fixture()
def client(syn_two_cuts):
    return TestClient(create_app(syn_two_cuts))


def test_api_cuts_and_default_cut(client):
    r = client.get("/api/cargable/cuts").json()
    assert [c["as_of"] for c in r["cuts"]] == ["2026-10-31", "2026-11-15"] and r["current"] == "a" * 12
    assert client.get("/api/cargable/summary").json()["as_of"] == "2026-11-15"


def test_api_as_of_selects_a_cut(client):
    old = client.get("/api/cargable/summary", params={"as_of": "2026-10-31"}).json()
    assert old["as_of"] == "2026-10-31" and old["total"]["chg"] == pytest.approx(0.9 * 1550 / 1900)
    assert client.get("/api/cargable/tree", params={"as_of": "2026-10-31", "path": "A"}).status_code == 200


def test_api_as_of_errors(client):
    assert client.get("/api/cargable/summary", params={"as_of": "2026-01-01"}).status_code == 404
    assert client.get("/api/cargable/summary", params={"as_of": "15/11/2026"}).status_code == 422


def test_api_evolution(client):
    r = client.get("/api/cargable/evolution", params={"period": "PTD"})
    assert r.status_code == 200 and r.json()["cuts"] == ["2026-10-31", "2026-11-15"]
    assert client.get("/api/cargable/evolution", params={"period": "YTD"}).status_code == 422


def test_api_evolution_without_cuts_is_404(tmp_path):
    c = TestClient(create_app(CargableRepository(tmp_path / "empty")))
    assert c.get("/api/cargable/evolution").status_code == 404
    assert c.get("/api/cargable/cuts").json() == {"current": None, "cuts": []}


# ---------- detail coverage (country / management level / job family / industry)
def test_detail_coverage_is_reported_when_only_part_of_the_population_has_it(syn):
    c = {c["id"]: c for c in syn.dq["checks"]}["detail-coverage"]
    assert c["status"] == "warn" and c["coverage"]["industry"] == pytest.approx(2 / 19)  # only the two Leadership leaves


def test_two_loads_do_not_collide(tmp_path):
    a = build_load(make_raw(), "a" * 64, "a.xlsx")
    b = build_load(make_raw(chg_scale=0.9), "b" * 64, "b.xlsx")
    assert a.load_id != b.load_id and a.manifest["as_of"] == b.manifest["as_of"]
