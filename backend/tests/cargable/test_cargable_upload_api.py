"""Cargar un corte por HTTP: códigos, y que ninguna ruta de lectura vea el corte antes de publicarlo."""

from __future__ import annotations

import io

import openpyxl
import pytest
from fastapi.testclient import TestClient

from app.cargable import upload
from app.cargable.api import create_app
from app.cargable.ingest import build_load
from app.cargable.panel_store import CargablePanelStore
from app.cargable.repo import CargableRepository
from tests.cargable.synthetic_detalle import DATE, make_raw

NAME = "Detalle_Cargable_261115.xlsx"


def _xlsx_bytes(raw) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    for row in raw.itertuples(index=False):
        ws.append([None if v is None or (isinstance(v, float) and v != v) else v for v in row])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


@pytest.fixture()
def client(tmp_path) -> TestClient:
    repo = CargableRepository(tmp_path / "loads")
    repo.save_load(build_load(make_raw(date=DATE.replace(month=10, day=31), chg_scale=0.9), "b" * 64, "syn_261031.xlsx"))
    app = create_app(repo, CargablePanelStore(tmp_path / "panel.sqlite"), upload.staging_repo(tmp_path / "staging"))
    return TestClient(app)


@pytest.fixture()
def nuevo() -> bytes:
    return _xlsx_bytes(make_raw())


def _post(client: TestClient, data: bytes, name: str = NAME):
    return client.post(
        "/api/cargable/loads/staged",
        files={"file": (name, data, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )


def test_the_whole_cycle_over_http(client: TestClient, nuevo: bytes) -> None:
    assert client.get("/api/cargable/loads/staged").json()["staged"] == []

    r = _post(client, nuevo)
    assert r.status_code == 201
    cut = r.json()
    assert cut["as_of"] == "2026-11-15" and cut["can_publish"] is True

    # el corte NO se ve en ninguna ruta de lectura mientras está en preparación
    assert "2026-11-15" not in [c["as_of"] for c in client.get("/api/cargable/cuts").json()["cuts"]]
    assert client.get("/api/cargable/summary").json()["as_of"] == "2026-10-31"

    assert len(client.get("/api/cargable/loads/staged").json()["staged"]) == 1
    assert client.get(f"/api/cargable/loads/staged/{cut['staged_id']}").status_code == 200

    p = client.post(f"/api/cargable/loads/staged/{cut['staged_id']}/publish")
    assert p.status_code == 200
    assert p.json()["as_of"] == "2026-11-15"

    # ahora sí
    assert "2026-11-15" in [c["as_of"] for c in client.get("/api/cargable/cuts").json()["cuts"]]
    assert client.get("/api/cargable/summary").json()["as_of"] == "2026-11-15"
    assert client.get("/api/cargable/loads/staged").json()["staged"] == []


def test_discarding_over_http(client: TestClient, nuevo: bytes) -> None:
    cut = _post(client, nuevo).json()
    assert client.delete(f"/api/cargable/loads/staged/{cut['staged_id']}").status_code == 204
    assert client.get("/api/cargable/loads/staged").json()["staged"] == []
    assert client.get("/api/cargable/summary").json()["as_of"] == "2026-10-31"


@pytest.mark.parametrize(
    ("data", "name", "status"),
    [(b"", NAME, 422), (b"no soy excel", NAME, 415), (b"PK\x03\x04" + b"0" * 40, "x.txt", 415)],
)
def test_bad_uploads_get_the_right_code(client: TestClient, data: bytes, name: str, status: int) -> None:
    r = _post(client, data, name)
    assert r.status_code == status
    assert r.json()["detail"]


def test_a_missing_file_is_a_422(client: TestClient) -> None:
    assert client.post("/api/cargable/loads/staged").status_code == 422


def test_unknown_staged_ids_are_404(client: TestClient) -> None:
    assert client.get("/api/cargable/loads/staged/noexiste").status_code == 404
    assert client.post("/api/cargable/loads/staged/noexiste/publish").status_code == 404
    assert client.delete("/api/cargable/loads/staged/noexiste").status_code == 404
