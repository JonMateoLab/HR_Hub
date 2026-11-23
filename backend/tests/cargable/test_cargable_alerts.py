"""Alert engine on the synthetic pivot (deterministic expectations) and on the real Detalle (against the official report)."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from app.cargable import alerts as A
from app.cargable.alerts import AlertConfigError, Config, evaluate, load_config
from app.cargable.api import create_app


def rule(rid="chg-vs-goal", metric="var_pp_exact", scopes=("service", "unit", "level"), alerta=-3.0, revisar=-1.0, **kw):
    base = {"id": rid, "name": rid, "metric": metric, "scopes": list(scopes), "max_depth": 2,
            "threshold": {"alerta": alerta, "revisar": revisar}, "min_fte": 0, "min_abs": {"PTD": 0, "QTD": 0},
            "requires_goal": metric == "var_pp_exact",
            "action_template": f"[{rid}] {{scope}}: {{chg}} vs {{goal}} {{source}} {{var}} pp, {{mon}} $K; top: {{top1}}"}
    base.update(kw)
    return base


def cfg(*rules):
    return Config(rules=list(rules), min_diff_pp=0.5, top_children=3)


# ---------- configuration
def test_default_config_loads_and_is_marked_provisional():
    c = load_config()
    assert {r["id"] for r in c.rules} == {"chg-vs-goal", "mon-drag", "chg-vs-prev-cut"}
    assert A.yaml.safe_load(A.ALERTS_PATH.read_text(encoding="utf-8"))["status"] == "provisional"


def test_config_validation(tmp_path):
    def write(body: str):
        p = tmp_path / "a.yaml"
        p.write_text(body, encoding="utf-8")
        return p

    with pytest.raises(AlertConfigError, match="unknown metric"):
        load_config(write("rules:\n  - {id: x, metric: nope, scopes: [service], threshold: {alerta: 1, revisar: 2}}"))
    with pytest.raises(AlertConfigError, match="duplicate"):
        r = "{id: x, metric: var_pp_exact, scopes: [service], threshold: {alerta: 1, revisar: 2}}"
        load_config(write(f"rules:\n  - {r}\n  - {r}"))
    with pytest.raises(AlertConfigError, match="scopes"):
        load_config(write("rules:\n  - {id: x, metric: var_pp_exact, scopes: [galaxy], threshold: {alerta: 1, revisar: 2}}"))
    with pytest.raises(AlertConfigError, match="threshold"):
        load_config(write("rules:\n  - {id: x, metric: var_pp_exact, scopes: [service], threshold: {alerta: 1}}"))


def test_thresholds_can_be_per_period():
    assert A._per_period({"PTD": -75, "QTD": -400}, "QTD") == -400.0
    assert A._per_period(-3, "PTD") == -3.0


# ---------- evaluation on the synthetic pivot
def test_service_and_level_alerts_with_expected_severity(syn):
    r = evaluate(syn, "PTD", cfg(rule(), rule("mon-drag", "mon_var_kusd", ("service", "unit"), -3.0, -1.0)))
    by = {(a["kind"], a["path"]): a for a in r["alerts"]}
    # service A: official goal 85.0 % vs 81.6 % => -3.42 pp exact -> ALERTA by both rules, ONE merged alert
    a = by[("service", "A")]
    assert a["severity"] == "ALERTA" and a["goal_source"] == "official" and a["goal_is_estimate"] is False
    assert sorted(h["rule"] for h in a["hits"]) == ["chg-vs-goal", "mon-drag"]
    assert a["var_pp_exact"] == pytest.approx((1550 / 1900 - 0.85) * 100)
    # Leadership: 55 % vs dynamic 60 % => -5 pp, estimated goal
    lead = by[("level", "level:Leadership")]
    assert lead["severity"] == "ALERTA" and lead["goal_source"] == "dynamic" and lead["goal_is_estimate"] is True
    # unit A > X: -3.8 $K crosses the mon-drag threshold, but NOT chg-vs-goal (+0.6 pp vs its estimated dynamic goal)
    unit = by[("unit", "A > X")]
    assert [h["rule"] for h in unit["hits"]] == ["mon-drag"] and unit["var_pp_exact"] > 0
    assert set(by) == {("unit", "A > X"), ("service", "A"), ("level", "level:Leadership")}
    assert r["summary"]["by_severity"] == {"ALERTA": 3, "REVISAR": 0}


def test_cause_names_top_contributors_and_category(syn):
    r = evaluate(syn, "PTD", cfg(rule()))
    by = {(a["kind"], a["path"]): a for a in r["alerts"]}
    top = by[("service", "A")]["cause"]["top_children"]
    assert [t["label"] for t in top] == ["X"] and top[0]["mon_var_kusd"] == pytest.approx(-3.8)
    assert top[0]["share_of_node"] == pytest.approx(-3.8 / -3.6)  # X alone explains more than 100 % (Y offsets +0.2)
    cat = by[("level", "level:Leadership")]["cause"]["category"]
    assert cat["category"] == "S&U" and cat["diff_pp"] > 20  # 45 % of its hours vs 18 % in Iberia
    assert by[("service", "A")]["cause"]["category"] is None  # the node IS the total: no excess over Iberia


def test_worst_severity_wins_and_text_follows_it(syn):
    soft = rule(alerta=-10.0, revisar=-3.0)  # -3.42 pp -> REVISAR
    hard = rule("mon-drag", "mon_var_kusd", ("service",), -3.0, -1.0)  # -3.6 $K -> ALERTA
    a = next(x for x in evaluate(syn, "PTD", cfg(soft, hard))["alerts"] if x["path"] == "A")
    assert a["severity"] == "ALERTA" and a["action"].startswith("[mon-drag]")
    assert {h["rule"]: h["severity"] for h in a["hits"]} == {"chg-vs-goal": "REVISAR", "mon-drag": "ALERTA"}


def test_guards_skip_small_nodes_noise_and_missing_goal(syn):
    r = evaluate(syn, "PTD", cfg(rule(min_fte=25)))
    assert r["alerts"] == [] and r["summary"]["skipped"]["small"] >= 1
    r = evaluate(syn, "PTD", cfg(rule(**{"min_abs": {"PTD": 50, "QTD": 50}})))
    assert r["alerts"] == [] and r["summary"]["skipped"]["below_min_abs"] >= 1
    # unit A > Y has no goal at all ("Sin objetivo"): it is skipped, never evaluated against an invented value
    r = evaluate(syn, "PTD", cfg(rule(alerta=100.0, revisar=100.0)))
    assert r["summary"]["skipped"]["no_goal"] >= 1 and "unit:A > Y" not in {f"{a['kind']}:{a['path']}" for a in r["alerts"]}


def test_units_are_labelled_with_their_full_path(syn):
    r = evaluate(syn, "PTD", cfg(rule(alerta=100.0, revisar=100.0)))
    units = [a for a in r["alerts"] if a["kind"] == "unit"]
    assert units and all(" " in a["label"] and a["label"] == a["path"] for a in units)
    assert any(a["label"] == "A > X" for a in units)
    assert "A > X:" in next(a for a in units if a["path"] == "A > X")["action"]


def test_thresholds_use_the_exact_variance_not_the_displayed_one(syn):
    # service A is -3.42 exact and prints -3.4 (81.6 - 85.0): threshold -3.4 separates the two conventions
    r = evaluate(syn, "PTD", cfg(rule(scopes=("service",), alerta=-3.45, revisar=-3.45)))
    assert r["alerts"] == []  # exact -3.4211 > -3.45
    r = evaluate(syn, "PTD", cfg(rule(scopes=("service",), alerta=-3.40, revisar=-3.40)))
    assert [a["severity"] for a in r["alerts"]] == ["ALERTA"]


def test_alert_ids_unique_sorted_and_strict_json(syn):
    r = evaluate(syn, "QTD", cfg(rule(alerta=100.0, revisar=100.0)))
    ids = [a["id"] for a in r["alerts"]]
    assert len(ids) == len(set(ids))
    sev = [A.SEVERITY_ORDER[a["severity"]] for a in r["alerts"]]
    assert sev == sorted(sev)
    json.dumps(r, allow_nan=False)
    assert all(a["provisional"] for a in r["alerts"]) and r["status"] == "provisional"


def test_invalid_period_is_rejected(syn):
    with pytest.raises(ValueError):
        evaluate(syn, "YTD", cfg(rule()))


def test_api_alerts_endpoint_on_synthetic(syn_repo):
    c = TestClient(create_app(syn_repo))
    r = c.get("/api/cargable/alerts", params={"period": "PTD"})
    assert r.status_code == 200 and r.json()["status"] == "provisional"
    assert c.get("/api/cargable/alerts", params={"period": "YTD"}).status_code == 422
