"""Data-quality alerts on the synthetic pivot, with hand-computed expectations (19 FTE, 1.900 available hours)."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from app.cargable.api import create_app
from app.cargable.quality import (
    CHECKS,
    QualityConfigError,
    evaluate_quality,
    load_quality_config,
    severity,
)
from app.cargable.repo import StoredLoad

CROSS_CUT = ["fte-total-change", "unit-fte-change", "prev-source-mismatch", "official-target-change"]


def edit(load: StoredLoad, fact=None, goals=None, as_of: str | None = None) -> StoredLoad:
    """A copy of the load with edited frames; an editing function may mutate in place or return a new frame."""
    f, g = load.fact.copy(), load.goals.copy()
    if fact:
        out = fact(f)
        f = f if out is None else out
    if goals:
        goals(g)
    manifest = {**load.manifest, "as_of": [as_of]} if as_of else load.manifest
    return StoredLoad(load.load_id, f, g, manifest, load.dq)


def by_rule(r, rule, period=None):
    return [a for a in r["alerts"] if a["rule"] == rule and (period is None or a["period"] == period)]


# ---------- configuration and severity
def test_default_config_is_valid_provisional_and_covers_every_check():
    cfg = load_quality_config()
    assert set(cfg.rules) == set(CHECKS)
    assert all(r["message"] and r["threshold_note"] for r in cfg.rules.values())  # every threshold is justified


def test_config_validation(tmp_path):
    def write(body: str):
        p = tmp_path / "q.yaml"
        p.write_text(body, encoding="utf-8")
        return p

    ok = "threshold: {alerta: 1, revisar: 0}\n    message: m"
    with pytest.raises(QualityConfigError, match="unknown quality rule"):
        load_quality_config(write(f"rules:\n  - id: nope\n    {ok}"))
    with pytest.raises(QualityConfigError, match="duplicate"):
        load_quality_config(write(f"rules:\n  - id: no-goal\n    {ok}\n  - id: no-goal\n    {ok}"))
    with pytest.raises(QualityConfigError, match="threshold needs"):
        load_quality_config(write("rules:\n  - id: no-goal\n    threshold: {alerta: 1}\n    message: m"))
    with pytest.raises(QualityConfigError, match="bad periods"):
        load_quality_config(write(f"rules:\n  - id: no-goal\n    periods: [YTD]\n    {ok}"))
    with pytest.raises(QualityConfigError, match="message is required"):
        load_quality_config(write("rules:\n  - id: no-goal\n    threshold: {alerta: 1, revisar: 0}"))


@pytest.mark.parametrize("value,expected", [(0.05, "ALERTA"), (0.03, "ALERTA"), (0.02, "REVISAR"), (0.01, "REVISAR"),
                                            (0.005, "INFO"), (0.0, None), (None, None), (float("nan"), None)])
def test_severity_levels(value, expected):
    assert severity(value, {"alerta": 0.03, "revisar": 0.01}) == expected


def test_severity_info_can_be_switched_off():
    assert severity(0.005, {"alerta": 0.03, "revisar": 0.01, "info": None}) is None
    assert severity(0.005, {"alerta": 0.03, "revisar": 0.01, "info": 0.004}) == "INFO"
    assert severity(0.0, {"alerta": 1, "revisar": 0.5, "info": 0.004}) is None


# ---------- single-cut rules
def test_no_goal_counts_the_fte_without_any_goal(syn):
    r = evaluate_quality(syn)
    ptd, qtd = by_rule(r, "no-goal", "PTD"), by_rule(r, "no-goal", "QTD")
    assert len(ptd) == len(qtd) == 1
    a = ptd[0]
    assert a["severity"] == "ALERTA" and a["value"] == pytest.approx(2 / 19)  # only A > Y has no goal
    assert a["evidence"]["top_nodes"] == [{"path": "A > Y", "fte": 2.0}] and a["evidence"]["leaves"] == 1
    assert a["message"] == ("2,0 FTE (10,5 %) con chargeability y sin objetivo oficial ni dinámico en 1 hojas: "
                            "se muestran como 'Sin objetivo'.")


def test_detail_coverage_reports_the_partially_filled_fields(syn):
    a = by_rule(evaluate_quality(syn), "detail-coverage", "PTD")[0]
    assert a["value"] == pytest.approx(17 / 19) and a["severity"] == "ALERTA"  # only Leadership carries country/industry...
    assert a["evidence"]["coverage"]["industry"] == pytest.approx(2 / 19)
    assert "89,5 %" in a["message"] and "country" in a["message"]


def test_clean_checks_stay_silent(syn):
    r = evaluate_quality(syn)
    for rid in ("category-overflow", "chg-over-capacity", "negative-values", "qtd-hours-without-fte",
                "not-assigned-share"):
        assert by_rule(r, rid) == [], rid


def test_negative_values_are_listed_with_their_fields(syn):
    def neg(f):
        f.loc[(f["node_path"] == "A > Y") & (f["period_type"] == "PTD"), "fte"] = -1.0

    a = by_rule(evaluate_quality(edit(syn, neg)), "negative-values", "PTD")[0]
    assert a["severity"] == "REVISAR" and a["value"] == 1.0  # no INFO level: any negative needs a look
    assert a["evidence"]["rows"][0]["path"] == "A > Y" and a["evidence"]["rows"][0]["negative_fields"] == ["fte"]
    assert by_rule(evaluate_quality(edit(syn, neg)), "negative-values", "QTD") == []  # only the PTD row was edited


def test_chargeable_hours_above_capacity_and_category_overflow(syn):
    def over(f):
        f.loc[(f["node_path"] == "A > X") & (f["level"] == "Analyst") & (f["period_type"] == "PTD"), "chg_hrs"] = 1200.0

    r = evaluate_quality(edit(syn, over))
    cap = by_rule(r, "chg-over-capacity", "PTD")[0]
    assert cap["value"] == pytest.approx(200 / 1900) and cap["severity"] == "ALERTA"
    assert cap["evidence"]["top_leaves"][0]["path"] == "A > X" and cap["evidence"]["top_leaves"][0]["excess_hrs"] == 200
    ov = by_rule(r, "category-overflow", "PTD")[0]
    # chargeable 1.550 -> 1.850 h, plus the 350 h of S&U that were already there: 2.200 h against 1.900 available
    assert ov["value"] == pytest.approx(2200 / 1900 - 1)
    assert ov["evidence"]["worst_leaves"][0]["ratio"] == pytest.approx(1.3)  # (1.200 + 100) / 1.000 on the edited leaf
    assert by_rule(r, "chg-over-capacity", "QTD") == []


def test_qtd_hours_without_fte_is_a_qtd_rule(syn):
    def left(f):
        f.loc[(f["node_path"] == "A > Y") & (f["period_type"] == "QTD"), "fte"] = 0.0

    r = evaluate_quality(edit(syn, left))
    (a,) = by_rule(r, "qtd-hours-without-fte")
    assert a["period"] == "QTD" and a["value"] == pytest.approx(800 / 7600) and a["severity"] == "ALERTA"
    assert a["evidence"]["units"] == ["A"] and a["evidence"]["top_nodes"][0]["path"] == "A > Y"
    assert a["message"].startswith("El 10,5 % de las horas disponibles del trimestre (1 hojas)")


def test_not_assigned_share_carries_its_business_impact(syn):
    def na(f):
        f.loc[f["industry"] == "Products", "industry"] = "Not Assigned"

    (a,) = by_rule(evaluate_quality(edit(syn, na)), "not-assigned-share")
    assert a["value"] == pytest.approx(2 / 19) and a["severity"] == "ALERTA" and a["period"] == "PTD"
    assert a["evidence"]["chg"] == pytest.approx(110 / 200) and a["evidence"]["mon_var_kusd"] == pytest.approx(-0.8)
    assert a["message"] == "2,0 FTE (10,5 %) sin industria asignada: chargeability 55,0 %, monetizada -0,8 $K."


# ---------- against the previous cut
def cuts(syn):
    """cur: unit A>Y grows from nothing to 120 FTE; prev: that unit absent and A>X has 300 more FTE."""
    def grow(f):
        f.loc[f["node_path"] == "A > Y", "fte"] = 120.0

    def shrink(f):
        f = f[f["node_path"] != "A > Y"].copy()
        f.loc[(f["node_path"] == "A > X") & (f["level"] == "Analyst"), "fte"] += 300.0
        return f.reset_index(drop=True)

    return edit(syn, grow), edit(syn, shrink, as_of="2026-10-31")


def test_cross_cut_rules_are_not_evaluated_without_a_previous_cut(syn):
    r = evaluate_quality(syn)
    assert sorted(r["summary"]["rules_not_evaluated"]) == sorted(CROSS_CUT)
    assert set(r["summary"]["rules_not_evaluated"].values()) == {"no previous cut"} and r["previous_as_of"] is None
    assert all(a["rule"] not in CROSS_CUT for a in r["alerts"])


def test_total_fte_jump_and_units_that_appear_or_change(syn):
    cur, prev = cuts(syn)
    r = evaluate_quality(cur, previous=prev)
    (t,) = by_rule(r, "fte-total-change")
    assert t["severity"] == "ALERTA" and t["value"] == pytest.approx(180 / 317)
    assert t["evidence"]["fte_now"] == 137 and t["evidence"]["fte_prev"] == 317
    assert "-180,0 FTE, -56,8 %" in t["message"] and "A (-180,0 FTE)" in t["message"]
    units = {a["key"]: a for a in by_rule(r, "unit-fte-change")}
    assert set(units) == {"A > X", "A > Y"}
    assert units["A > X"]["severity"] == "ALERTA" and units["A > X"]["evidence"]["event"] == "baja"
    assert units["A > X"]["evidence"]["delta"] == -300
    assert units["A > Y"]["severity"] == "REVISAR" and units["A > Y"]["evidence"]["event"] == "aparece"  # 0 -> 120 FTE
    assert units["A > Y"]["message"] == "A > Y: aparece, de 0,0 a 120,0 FTE (+120,0)."
    assert r["previous_as_of"] == "2026-10-31" and r["summary"]["rules_not_evaluated"] == {}


def test_a_parent_is_not_reported_when_a_child_explains_its_change(syn):
    def nest(f):
        f.loc[f["node_path"] == "A > X", "node_path"] = "A > X > Z"

    def shrink(f):
        nest(f)
        f.loc[(f["node_path"] == "A > X > Z") & (f["level"] == "Analyst"), "fte"] += 300.0

    cur, prev = edit(syn, nest), edit(syn, shrink, as_of="2026-10-31")
    keys = [a["key"] for a in by_rule(evaluate_quality(cur, previous=prev), "unit-fte-change")]
    assert keys == ["A > X > Z"]  # 'A > X' moved by the same -300: one event, one alert


def test_previous_value_reported_by_the_source_must_match_the_previous_cut(syn):
    cur, prev = cuts(syn)
    (a,) = by_rule(evaluate_quality(cur, previous=prev), "prev-source-mismatch")
    # the source says previous was 79.2 % (1505/1900) but the cut we hold says 81.6 % (1550/1900)
    assert a["value"] == pytest.approx((1550 - 1505) / 1900 * 100) and a["severity"] == "ALERTA"
    assert a["evidence"]["worst"][0]["prev_source"] == pytest.approx(1505 / 1900)

    def consistent(g):
        g.loc[g["period_type"] == "PTD", "prev_chg"] = 1550 / 1900

    same = edit(syn, goals=consistent)
    assert by_rule(evaluate_quality(same, previous=edit(syn, as_of="2026-10-31")), "prev-source-mismatch") == []


def test_official_target_change_is_flagged(syn):
    prev = edit(syn, as_of="2026-10-31")
    assert by_rule(evaluate_quality(syn, previous=prev), "official-target-change") == []

    def retarget(g):
        g.loc[(g["period_type"] == "PTD") & (g["scope"] == "total"), "official_target"] = 0.88

    (a,) = by_rule(evaluate_quality(edit(syn, goals=retarget), previous=prev), "official-target-change")
    assert a["value"] == pytest.approx(2.0) and a["severity"] == "ALERTA" and "Total Iberia" in a["message"]


def test_findings_are_ordered_unique_and_strict_json(syn):
    cur, prev = cuts(syn)
    r = evaluate_quality(cur, previous=prev)
    ids = [a["id"] for a in r["alerts"]]
    assert len(ids) == len(set(ids))
    order = [{"ALERTA": 0, "REVISAR": 1, "INFO": 2}[a["severity"]] for a in r["alerts"]]
    assert order == sorted(order)
    assert all(a["kind"] == "quality" and a["provisional"] for a in r["alerts"])
    json.dumps(r, allow_nan=False)
    s = r["summary"]
    assert s["total"] == len(r["alerts"]) and sum(s["by_severity"].values()) == s["total"]


# ---------- API
def test_api_quality_alerts_use_the_previous_cut_and_the_old_quality_endpoint_still_works(syn_two_cuts):
    c = TestClient(create_app(syn_two_cuts))
    now = c.get("/api/cargable/quality/alerts").json()
    assert now["as_of"] == "2026-11-15" and now["previous_as_of"] == "2026-10-31"
    first = c.get("/api/cargable/quality/alerts", params={"as_of": "2026-10-31"}).json()
    assert first["previous_as_of"] is None and sorted(first["summary"]["rules_not_evaluated"]) == sorted(CROSS_CUT)
    assert c.get("/api/cargable/quality/alerts", params={"as_of": "15/11/2026"}).status_code == 422
    assert c.get("/api/cargable/quality/alerts", params={"as_of": "2026-01-01"}).status_code == 404
    assert c.get("/api/cargable/quality").status_code == 200  # the raw ingest report is untouched
    json.loads(c.get("/api/cargable/quality/alerts").text, parse_constant=lambda k: pytest.fail(f"non-strict {k}"))
