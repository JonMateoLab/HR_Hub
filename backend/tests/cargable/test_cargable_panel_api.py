"""Mi panel por HTTP: códigos, aislamiento por dueño y el aviso del corte.

El almacén se pasa SIEMPRE por parámetro: un test no debe escribir en la base de datos real del usuario.
"""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from app.cargable.api import create_app
from app.cargable.ingest import build_load
from app.cargable.panel_store import CargablePanelStore
from app.cargable.repo import CargableRepository
from tests.cargable.synthetic_detalle import DATE, make_raw

FOCUS = {"kind": "focus", "definition": {"by": "level"}, "period": "PTD"}


@pytest.fixture()
def client(tmp_path) -> TestClient:
    repo = CargableRepository(tmp_path / "loads")
    repo.save_load(build_load(make_raw(date=DATE.replace(month=10, day=31), chg_scale=0.9), "b" * 64, "syn_261031.xlsx"))
    repo.save_load(build_load(make_raw(), "a" * 64, "syn_261115.xlsx"))
    return TestClient(create_app(repo, CargablePanelStore(tmp_path / "panel.sqlite")))


def test_an_empty_panel_is_an_empty_list(client: TestClient) -> None:
    r = client.get("/api/cargable/panel")
    assert r.status_code == 200
    assert r.json()["cards"] == []


def test_save_list_and_delete(client: TestClient) -> None:
    r = client.post("/api/cargable/panel", json=FOCUS)
    assert r.status_code == 201
    card = r.json()["card"]
    assert r.json()["created"] is True

    assert len(client.get("/api/cargable/panel").json()["cards"]) == 1

    assert client.delete(f"/api/cargable/panel/{card['id']}").status_code == 204
    assert client.get("/api/cargable/panel").json()["cards"] == []


def test_rendering_returns_figures_and_the_cut_used(client: TestClient) -> None:
    card = client.post("/api/cargable/panel", json={**FOCUS, "cut_mode": "latest"}).json()["card"]
    body = client.get(f"/api/cargable/panel/{card['id']}").json()
    assert body["stale"] is False
    assert body["as_of_used"]
    assert body["payload"]["node"]["chg"] is not None
    json.dumps(body, allow_nan=False)  # JSON estricto: ni NaN ni inf


def test_a_pinned_card_keeps_its_cut_and_a_live_one_says_it_moved(client: TestClient) -> None:
    cuts = client.get("/api/cargable/cuts").json()["cuts"]
    old = cuts[0]["as_of"]
    pinned = client.post("/api/cargable/panel", json={**FOCUS, "cut_mode": "pinned", "as_of": old}).json()["card"]
    live = client.post("/api/cargable/panel", json={**FOCUS, "cut_mode": "latest", "as_of": old}).json()["card"]

    rp = client.get(f"/api/cargable/panel/{pinned['id']}").json()
    rl = client.get(f"/api/cargable/panel/{live['id']}").json()
    assert rp["as_of_used"] == old and rp["moved"] is False
    assert rl["as_of_used"] == cuts[-1]["as_of"] and rl["moved"] is True


def test_list_with_render_brings_the_figures(client: TestClient) -> None:
    client.post("/api/cargable/panel", json={**FOCUS, "cut_mode": "latest"})
    plain = client.get("/api/cargable/panel").json()["cards"][0]
    assert "payload" not in plain
    rendered = client.get("/api/cargable/panel", params={"render": "true"}).json()["cards"][0]
    assert rendered["payload"]["node"]["chg"] is not None


def test_a_card_of_another_user_is_a_404(client: TestClient) -> None:
    card = client.post("/api/cargable/panel", json=FOCUS, headers={"X-Cargable-User": "ana"}).json()["card"]
    assert client.get("/api/cargable/panel", headers={"X-Cargable-User": "luis"}).json()["cards"] == []
    for call in (
        lambda: client.get(f"/api/cargable/panel/{card['id']}", headers={"X-Cargable-User": "luis"}),
        lambda: client.delete(f"/api/cargable/panel/{card['id']}", headers={"X-Cargable-User": "luis"}),
        lambda: client.patch(f"/api/cargable/panel/{card['id']}", json={"title": "mía"}, headers={"X-Cargable-User": "luis"}),
    ):
        assert call().status_code == 404
    assert client.get(f"/api/cargable/panel/{card['id']}", headers={"X-Cargable-User": "ana"}).status_code == 200


def test_patch_changes_title_and_cut_mode(client: TestClient) -> None:
    card = client.post("/api/cargable/panel", json={**FOCUS, "cut_mode": "pinned"}).json()["card"]
    r = client.patch(f"/api/cargable/panel/{card['id']}", json={"title": "Comité de diciembre", "cut_mode": "latest"})
    assert r.status_code == 200
    assert r.json()["title"] == "Comité de diciembre"
    assert r.json()["cut_mode"] == "latest"


def test_a_bad_definition_is_refused(client: TestClient) -> None:
    assert client.post("/api/cargable/panel", json={**FOCUS, "definition": {"by": "cliente"}}).status_code == 422
    assert client.post("/api/cargable/panel", json={**FOCUS, "kind": "otra"}).status_code == 422
    assert client.post("/api/cargable/panel", json={**FOCUS, "cut_mode": "cuando_sea"}).status_code == 422


def test_an_unknown_card_is_a_404(client: TestClient) -> None:
    assert client.get("/api/cargable/panel/noexiste").status_code == 404
    assert client.delete("/api/cargable/panel/noexiste").status_code == 404
