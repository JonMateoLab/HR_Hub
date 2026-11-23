"""B6: /missing-rev is editable (sí / no / parcial, fecha prevista, comentario), filterable, with header and history.
SYNTHETIC data (one Missing Rev row: CON · M1, Sub-Ind LS -> block NS); the real-number checks are -m data.

TRACE: REQ FR-08; K-019, K-059; review 2026-10-27 B6
"""

from __future__ import annotations

import sqlite3

import openpyxl
import pytest

from app.api import schemas as S
from app.engine.export import export_prd_close

C = "CON · M1"


def put(client, **body):
    return client.put("/api/missing-rev", json={"contract": C, **body})


def test_row_carries_perimeter_and_block_SYNTHETIC(synthetic_client):
    (r,) = [S.MissingRevRow.model_validate(x) for x in synthetic_client.get("/api/missing-rev").json()]
    assert (r.service_group, r.sub_ind, r.sub_cg, r.responsable, r.estado) == (
        "CON",
        "LS",
        "LS",
        "NS",
        "sin_revisar",
    )
    assert r.updated_by is None and r.mm_cluster is None  # the synthetic MR row has no segment


def test_three_state_edit_validation_and_history_SYNTHETIC(synthetic_client):
    r = put(synthetic_client, recoverability="parcial", date="2026-11-30", comment="mitad en noviembre")
    assert r.status_code == 200
    body = r.json()
    assert (body["recoverability"], body["estado"], body["recoverable"]) == ("parcial", "parcial", None)
    assert body["updated_by"] and body["updated_at"]
    put(synthetic_client, recoverability="si", date="2026-11-30", comment="mitad en noviembre")
    h = synthetic_client.get("/api/missing-rev/history", params={"contract": C}).json()
    assert [(e["field_label"], e["before"], e["after"]) for e in h[:1]] == [
        ("¿Recuperable?", "Parcial", "Sí")
    ]
    assert {e["field"] for e in h} == {"recoverability", "date", "comment"} and all(e["author"] for e in h)
    # no change -> no new history
    put(synthetic_client, recoverability="si", date="2026-11-30", comment="mitad en noviembre")
    assert len(synthetic_client.get("/api/missing-rev/history", params={"contract": C}).json()) == len(h)


@pytest.mark.parametrize(
    ("body", "msg"),
    [
        ({"recoverability": "quizá"}, "¿Recuperable? debe ser Sí, No o Parcial."),
        ({"date": "30/11/2026"}, "La fecha prevista de facturación debe ser una fecha válida (AAAA-MM-DD)."),
        ({"date": "2026-02-30"}, "La fecha prevista de facturación debe ser una fecha válida (AAAA-MM-DD)."),
        ({"recoverability": "no", "date": "2026-11-30"}, "Un Missing Rev no recuperable no puede tener fecha prevista de facturación."),
        ({"comment": "x" * 501}, "El comentario no puede superar 500 caracteres."),
    ],
)  # fmt: skip
def test_validation_errors_are_spanish_SYNTHETIC(synthetic_client, body, msg):
    r = put(synthetic_client, **body)
    assert r.status_code == 422 and r.json()["detail"] == msg
    assert synthetic_client.get("/api/missing-rev/history", params={"contract": C}).json() == []


def test_filters_and_summary_SYNTHETIC(synthetic_client):
    assert len(synthetic_client.get("/api/missing-rev", params={"responsable": "NS"}).json()) == 1
    assert synthetic_client.get("/api/missing-rev", params={"responsable": "JC"}).json() == []
    assert synthetic_client.get("/api/missing-rev", params={"estado": "recuperable"}).json() == []
    assert synthetic_client.get("/api/missing-rev", params={"estado": "raro"}).status_code == 422
    put(synthetic_client, recoverability="no", comment="cliente no acepta")
    s = synthetic_client.get("/api/missing-rev/summary", params={"estado": "sin_revisar"}).json()
    assert s["total"] == pytest.approx(150.0) and s["filtered_rows"] == 0 and s["filtered_total"] == 0
    assert sum(x["amount"] for x in s["by_service_group"]) == pytest.approx(s["total"])
    assert {e["estado"]: e["rows"] for e in s["by_estado"]} == {
        "sin_revisar": 0, "recuperable": 0, "parcial": 0, "no_recuperable": 1,
    }  # fmt: skip
    assert s["bau_k"] is None and s["bau_note"] == "BAU: sin referencia configurada"
    assert s["impact_bps"] == pytest.approx((s["cci_pct_incl_mr"] - s["cci_pct"]) * 10_000)
    assert [o["value"] for o in s["options"]["responsable"]] == ["NS"]


def test_lens_and_export_read_the_same_tracking_SYNTHETIC(synthetic_client, synthetic_state, tmp_path):
    put(synthetic_client, recoverability="parcial", date="2026-12-01", comment="parte en diciembre")
    p = S.LensPage.model_validate(synthetic_client.get("/api/lenses/responsable?block=NS").json())
    tasks = [
        t for s in p.sections if s.id == "my_actions" for t in s.data["tasks"] if t["kind"] == "missing_rev"
    ]
    assert tasks[0]["status"] == "parcial" and tasks[0]["date"] == "2026-12-01"
    out = export_prd_close(synthetic_state.repo, tmp_path / "x.xlsx", tracking_db=synthetic_state.tracking_db)
    ws = openpyxl.load_workbook(out)["Missing Rev"]
    hdr = next(r for r in range(1, 10) if ws.cell(r, 1).value == "Qtr")
    h = {ws.cell(hdr, c).value: c for c in range(1, ws.max_column + 1)}
    row = hdr + 1
    got = {
        k: ws.cell(row, h[k]).value
        for k in ("¿Recuperable?", "Fecha", "Comentarios", "Responsable", "Estado")
    }
    assert got == {
        "¿Recuperable?": "Parcial", "Fecha": "2026-12-01", "Comentarios": "parte en diciembre",
        "Responsable": "NS", "Estado": "Parcial",
    }  # fmt: skip
    assert ws.cell(row, h["Actualizado por"]).value


def test_pre_b6_database_is_still_read_and_migrated_on_write_SYNTHETIC(synthetic_client, synthetic_state):
    db = synthetic_state.tracking_db
    period = synthetic_client.get("/api/loads/current").json()
    with sqlite3.connect(db) as c:
        c.execute(
            "CREATE TABLE missing_rev_tracking (period TEXT NOT NULL, contract TEXT NOT NULL, recoverable INTEGER,"
            " date TEXT, comment TEXT, author TEXT NOT NULL DEFAULT 'local', updated_at TEXT NOT NULL,"
            " PRIMARY KEY (period, contract))"
        )
        from app.api.state import AppState  # noqa: F401

        key = synthetic_state.current().period_key
        c.execute(
            "INSERT INTO missing_rev_tracking VALUES (?,?,?,?,?,?,?)",
            (key, C, 0, None, "viejo", "ana", "2026-10-01T00:00:00+00:00"),
        )
    assert period
    r = synthetic_client.get("/api/missing-rev").json()[0]
    assert (r["recoverability"], r["estado"], r["updated_by"]) == ("no", "no_recuperable", "ana")
    assert put(synthetic_client, recoverability="si", comment="viejo").status_code == 200
