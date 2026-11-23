"""REAL-data lane (-m data) of the alert coherence round (review 2026-10-27 A1/A4/B7), Sep FY27 Book1.

TRACE: REQ FR-09; review A1, A4a-c, A4e, B7
"""

from __future__ import annotations

import re

import pytest

pytestmark = pytest.mark.data


def page(real_client, lens):
    r = real_client.get(f"/api/lenses/{lens}")
    assert r.status_code == 200, r.text
    return r.json()


def test_missing_rev_total_is_broken_down_by_service_group(real_client):
    p = page(real_client, "cg-lead")
    a = next(x for x in p["alerts"] if x["rule"].startswith("Missing Rev") and x["level"] == "summary")
    assert a["value"] == pytest.approx(1253.61, abs=0.01) and a["severity"] == "ALERTA"
    assert "Reclamar a CON" not in a["action"]
    assert "CON 739,70 · SC 215,85 · SI 201,15 · resto 96,91 k$" in a["action"]
    assert a["owner"]


def test_missing_rev_same_rule_same_bands_in_every_lens(real_client):
    for lens in ("cg-lead", "clusters", "mid-market", "top-clients"):
        for a in page(real_client, lens)["alerts"]:
            if a["rule"].startswith("Missing Rev"):
                assert a["severity"] == ("ALERTA" if a["value"] >= 500 else "REVISAR"), (lens, a["value"])
                assert a["severity_reason"]


def test_every_alert_has_an_owner_except_controls_and_agenda_items(real_client):
    for lens in ("cg-lead", "clusters", "mid-market", "top-clients", "responsable"):
        p = page(real_client, lens)
        for a in p["alerts"]:
            assert (a["owner"] is None) == (a["level"] == "control"), (lens, a["id"])
        for s in p["sections"]:
            if s["id"] == "agenda":
                assert all(i["owner"] for i in s["data"]["items"])


def test_mid_market_industrial_equipment_is_alerta_with_note(real_client):
    p = page(real_client, "mid-market")
    data = next(s for s in p["sections"] if s["id"] == "compliance")["data"]
    rows = [*data["rows"], *data["anomalies"]]  # the plan-mapping anomaly is listed apart from the bars
    ie = next(r for r in data["anomalies"] if r["label"] == "Industrial Equipment")
    assert ie["severity"] == "ALERTA" and "anómalo" in ie["note"]
    for r in rows:
        want = (
            "ALERTA"
            if r["compliance"]["value"] < 80
            else "REVISAR"
            if r["compliance"]["value"] < 95
            else "OK"
        )
        assert r["severity"] == want, r["label"]


def test_acciona_has_a_revenue_below_plan_signal_with_reason(real_client):
    p = page(real_client, "top-clients")
    acc = next(
        r
        for s in p["sections"]
        if s["kind"] == "accounts"
        for r in s["data"]["rows"]
        if r["label"] == "ACCIONA"
    )
    (hit,) = [h for h in acc["signals"] if h["id"] == "rev-below-plan"]
    assert re.search(r"Revenue −23,7\d? % vs plan \(umbral −5,00? %\)", hit["reason"])


def test_total_of_blocks_is_labelled(real_client):
    d = next(s for s in page(real_client, "responsable")["sections"] if s["id"] == "my_vs_total")["data"]
    assert d["total_label"] == "Total de los bloques (cuentas asignadas)"
    assert any("No es el Total SPP PRD" in n for n in d["notes"])
