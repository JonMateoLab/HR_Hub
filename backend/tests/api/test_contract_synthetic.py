"""SYNTHETIC-data contract tests: every response validates against the pydantic mirror of types.ts,
plus API invariants. No real data is used here (the real-data lane is test_real_data.py).

TRACE: REQ FR-06..FR-12 (TDS §8); frontend/src/lib/types.ts; TDS §9 inv. 1
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.agents.diagnostico.engine import encode_path
from app.api import nodes as N
from app.api import schemas as S
from app.api.main import create_app
from app.engine.views import build_view

LENSES = ["cg-lead", "top-clients", "clusters", "mid-market", "responsable"]
TYPES_TS = Path(__file__).resolve().parents[3] / "frontend" / "src" / "lib" / "types.ts"


def ok(r):
    assert r.status_code == 200, r.text
    return r.json()


def test_load_quality_filters_validate(synthetic_client):
    load = S.Load.model_validate(ok(synthetic_client.get("/api/loads/current")))
    assert load.period.startswith("Sep") and load.rows_by_source["MMB"] > 0
    q = S.DQReport.model_validate(ok(synthetic_client.get("/api/quality")))
    assert load.dq_summary.issues == len(q.issues)
    f = S.FiltersResponse.model_validate(ok(synthetic_client.get("/api/filters")))
    assert "Spain" in f.country and "Q1" in f.period


@pytest.mark.parametrize("lens", LENSES)
def test_lens_validates_and_units(synthetic_client, lens):
    r = S.LensResponse.model_validate(ok(synthetic_client.get(f"/api/lenses/{lens}")))
    assert [c.kpi for c in r.cards] == ["Revenue", "CCI%", "Sales", "Missing Rev"]
    rev = r.cards[0]
    assert rev.unit == "k$" and rev.vs_plan.unit == "k$"
    assert rev.vs_lfy.unit == "k€"  # restated / prior year are k€ and never mixed with k$
    cci = r.cards[1]
    assert cci.unit == "ratio" and cci.vs_plan.unit == "pp" and cci.vs_plan.pct is None


def test_unknown_lens_and_bad_filters(synthetic_client):
    assert synthetic_client.get("/api/lenses/nope").status_code == 404
    assert synthetic_client.get("/api/lenses/cg-lead", params={"filters": "{bad"}).status_code == 422
    assert (
        synthetic_client.get("/api/lenses/cg-lead", params={"filters": '{"colour":"red"}'}).status_code == 422
    )


def test_card_value_is_engine_view_value(synthetic_client, synthetic_state):
    """One call site: card == lens view cell == engine build_view value."""
    body = ok(synthetic_client.get("/api/lenses/cg-lead"))
    root = build_view(
        synthetic_state.current().fact, synthetic_state.defs["sub-cg"], defs=synthetic_state.defs
    )
    sub_cg = next(c for c in body["view"]["children"] if c["label"] == "Sub CG")
    card = {c["kpi"]: c for c in body["cards"]}
    assert card["Revenue"]["value"] == root.kpis["Revenue"] == sub_cg["kpis"]["Revenue"]["value"]
    assert card["Revenue"]["vs_plan"]["abs"] == root.kpis["Revenue B/(W) Plan"]  # standard variant (ADR-0003)
    assert card["Sales"]["value"] == root.kpis["Sales"]
    assert card["CCI%"]["value"] == root.kpis["CCI%"]
    assert card["Missing Rev"]["value"] == root.kpis["Missing Revenues"] == 150.0


def test_global_filter_recomputes(synthetic_client):
    all_ = ok(synthetic_client.get("/api/lenses/cg-lead"))["cards"][0]["value"]
    sd = ok(synthetic_client.get("/api/lenses/cg-lead", params={"filters": '{"dimension":"Operations"}'}))
    assert sd["cards"][0]["value"] == pytest.approx(all_)  # all synthetic rows are OPERATIONS
    none = ok(synthetic_client.get("/api/lenses/cg-lead", params={"filters": '{"country":"Portugal"}'}))
    assert none["cards"][0]["value"] == 0


def test_view_and_drill_invariants(synthetic_client):
    v = S.ViewNode.model_validate(ok(synthetic_client.get("/api/views/sub-cg")))
    assert v.path == "" and len(v.children) >= 3
    kid = next(c for c in v.children if c.label == "LS")
    d = S.DrillResponse.model_validate(
        ok(synthetic_client.get("/api/drill", params={"view": "sub-cg", "path": kid.path, "page_size": 500}))
    )
    assert d.total == len(d.book1_rows) > 0
    rev = sum(r["Revenue"] or 0 for r in d.book1_rows)
    assert rev == pytest.approx(kid.kpis["Revenue"].value)  # rows add up to the cell (FR-07)
    assert sum(c.kpis["Revenue"].value for c in d.children) == pytest.approx(kid.kpis["Revenue"].value)
    assert "Revenue" in d.formula and "filas de Book1" in d.formula


def test_drill_csv_matches_drill_rows(synthetic_client):
    v = S.ViewNode.model_validate(ok(synthetic_client.get("/api/views/sub-cg")))
    kid = next(c for c in v.children if c.label == "LS")
    params = {"view": "sub-cg", "path": kid.path}
    d = S.DrillResponse.model_validate(
        ok(synthetic_client.get("/api/drill", params={**params, "page_size": 500}))
    )
    r = synthetic_client.get("/api/drill.csv", params=params)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    lines = r.text.lstrip("\ufeff").strip().splitlines()
    assert len(lines) - 1 == d.total  # header + one line per Book1 row


def test_lens_id_works_as_view_id_and_composite_paths(synthetic_client):
    body = ok(synthetic_client.get("/api/lenses/cg-lead"))
    child = body["view"]["children"][0]
    sub = S.ViewNode.model_validate(
        ok(synthetic_client.get("/api/views/cg-lead", params={"path": child["path"]}))
    )
    assert sub.label == child["label"]
    S.DrillResponse.model_validate(
        ok(synthetic_client.get("/api/drill", params={"view": "cg-lead", "path": f"{child['path']} › LS"}))
    )
    assert synthetic_client.get("/api/views/cg-lead", params={"path": "Nope"}).status_code == 404


def test_alerts_validate_and_deterministic(synthetic_client):
    a1 = S.AlertsResponse.model_validate(ok(synthetic_client.get("/api/alerts")))
    a2 = S.AlertsResponse.model_validate(ok(synthetic_client.get("/api/alerts")))
    assert a1 == a2 and a1.thresholds
    assert all(len(a.contributors) <= 3 and a.drill_link.startswith("/") for a in a1.alerts)
    only = ok(synthetic_client.get("/api/alerts", params={"level": "sub_cg"}))["alerts"]
    assert only and all(a["level"] == "sub_cg" for a in only)


def test_missing_rev_edit_survives_restart(synthetic_client, synthetic_state):
    rows = [S.MissingRevRow.model_validate(r) for r in ok(synthetic_client.get("/api/missing-rev"))]
    assert len(rows) == 1 and rows[0].missing_revenue == 150.0 and rows[0].recoverable is None
    put = synthetic_client.put(
        "/api/missing-rev",
        json={"contract": rows[0].contract, "recoverable": True, "date": "2026-11-15", "comment": "x"},
    )
    assert put.status_code == 200 and put.json()["recoverable"] is True
    assert synthetic_client.put("/api/missing-rev", json={"contract": "nope"}).status_code == 404
    with TestClient(create_app(synthetic_state, autoload=False)) as again:  # "reload"
        row = again.get("/api/missing-rev").json()[0]
    assert (row["recoverable"], row["date"], row["comment"]) == (True, "2026-11-15", "x")


def test_reconciliation_without_report_is_empty_not_100(synthetic_client):
    assert S.ReconciliationReport.model_validate(ok(synthetic_client.get("/api/reconciliation"))).sheets == []


def test_ask_is_503_pending_t4(synthetic_client):
    r = synthetic_client.post("/api/ask", json={"question": "hola"})
    assert r.status_code == 503 and r.json()["detail"] == "Consulta no disponible: CLI no disponible en tests"
    assert {"conversation_id", "turn_id"} <= set(r.json())


def test_no_load_is_404(tmp_path):
    from app.api.state import AppState
    from app.repo.parquet import ParquetRepository

    st = AppState(repo=ParquetRepository(tmp_path), auto_book1=None, tracking_db=tmp_path / "t.sqlite")
    with TestClient(create_app(st, autoload=False)) as c:
        assert c.get("/api/loads/current").status_code == 404
        assert c.get("/api/lenses/cg-lead").status_code == 404


def test_post_loads_rejects_bad_path(synthetic_client):
    r = synthetic_client.post("/api/loads", json={"path": "/nonexistent/Book1.xlsx"})
    assert r.status_code == 422


def test_cors_only_portal_origins(synthetic_client):
    for origin, allowed in [
        ("http://localhost:3000", True),
        ("http://localhost:3001", True),
        ("http://evil.example", False),
    ]:
        r = synthetic_client.get("/api/loads/current", headers={"Origin": origin})
        assert (r.headers.get("access-control-allow-origin") == origin) is allowed


def test_path_roundtrip_with_blank_and_trailing_space():
    labels = ("Consumer ", None, "A&D")
    assert N.decode_path(encode_path(labels)) == labels
    assert N.decode_path("") == ()


def _ts_fields(name: str) -> set[str]:
    src = TYPES_TS.read_text(encoding="utf-8")
    body = re.search(rf"export interface {name}\b[^{{]*\{{(.*?)\n\}}", src, re.S).group(1)
    return set(re.findall(r"^\s{2}(\w+)\??:", body, re.M))


@pytest.mark.parametrize(
    ("ts_name", "model"),
    [
        ("Load", S.Load), ("DQSummary", S.DQSummary), ("DQIssue", S.DQIssue), ("DQReport", S.DQReport),
        ("KpiValue", S.KpiValue), ("Delta", S.Delta), ("KpiCard", S.KpiCard), ("ViewNode", S.ViewNode),
        ("ViewSummary", S.ViewSummary), ("Contributor", S.Contributor), ("Alert", S.Alert),
        ("ThresholdInfo", S.ThresholdInfo), ("LensResponse", S.LensResponse), ("AlertsResponse", S.AlertsResponse),
        ("DrillResponse", S.DrillResponse), ("MissingRevRow", S.MissingRevRow),
        ("ReconciliationSheet", S.ReconciliationSheet), ("LensFilter", S.LensFilter),
        ("LensFilterOption", S.LensFilterOption), ("Me", S.MeResponse),
        ("ContextItem", S.ContextItem), ("ContextUsed", S.ContextUsed),
        ("NextStep", S.NextStep), ("Alternative", S.Alternative), ("Correction", S.Correction),
        ("CorrectionReplaced", S.CorrectionReplaced),
    ],
)  # fmt: skip
def test_models_mirror_types_ts(ts_name, model):
    if not TYPES_TS.exists():
        pytest.skip(f"SKIPPED (not passed): {TYPES_TS} not found")
    if "export interface LensResponse" not in TYPES_TS.read_text(encoding="utf-8"):  # marker of the SPP portal's types
        pytest.skip("SKIPPED (not passed): frontend types.ts is not the SPP portal's (e.g. the Chargeability Monitor)")
    assert set(model.model_fields) == _ts_fields(ts_name)
