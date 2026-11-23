"""Alerts against the previous cut (rule ``chg-vs-prev-cut``) on synthetic pivots with hand-computed expectations.

Current cut: every chargeable hour x0.8 (a 20 % relative drop everywhere) against a previous cut at x1.0.
"""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from app.cargable.alerts import evaluate
from app.cargable.api import create_app
from app.cargable.ingest import build_load
from tests.cargable.conftest import stored
from tests.cargable.synthetic_detalle import DATE, make_raw
from tests.cargable.test_cargable_alerts import cfg, rule

PREV_RULE = rule(
    "chg-vs-prev-cut", "var_prev_cut_pp", ("service", "unit", "level"), alerta=-4.0, revisar=-2.0,
    requires_goal=False,
    action_template="[prev] {scope}: cae {var_prev} pp ({chg} frente a {prev_chg}); mayor caída: {top1}; {cat}")


def cuts(cur_scale: float, prev_scale: float = 1.0):
    cur = stored(build_load(make_raw(chg_scale=cur_scale), "a" * 64, "cur.xlsx"))
    prev = stored(build_load(make_raw(date=DATE.replace(month=10, day=31), chg_scale=prev_scale), "b" * 64, "prev.xlsx"))
    return cur, prev


def by_key(r):
    return {(a["kind"], a["path"]): a for a in r["alerts"]}


def test_drop_against_previous_cut_is_flagged_with_exact_values():
    cur, prev = cuts(0.8)
    r = evaluate(cur, "PTD", cfg(PREV_RULE), previous=prev)
    a = by_key(r)[("service", "A")]
    assert a["severity"] == "ALERTA" and [h["rule"] for h in a["hits"]] == ["chg-vs-prev-cut"]
    assert a["hits"][0]["value"] == pytest.approx((0.8 * 1550 / 1900 - 1550 / 1900) * 100)  # -16.32 pp, exact
    assert a["cause_prev"]["prev_as_of"] == "2026-10-31" and a["cause_prev"]["prev_chg"] == pytest.approx(1550 / 1900)
    assert r["summary"]["previous_as_of"] == "2026-10-31" and r["summary"]["rules_not_evaluated"] == {}
    lead = by_key(r)[("level", "level:Leadership")]
    assert lead["hits"][0]["value"] == pytest.approx((0.44 - 0.55) * 100)  # the level is compared with ITS OWN previous value


def test_cause_names_the_children_that_lost_the_most_hours_and_the_category_that_grew():
    cur, prev = cuts(0.8)
    cp = by_key(evaluate(cur, "PTD", cfg(PREV_RULE), previous=prev))[("service", "A")]["cause_prev"]
    x, y = cp["top_children"]
    assert [x["label"], y["label"]] == ["X", "Y"]  # ordered by chargeable hours lost
    assert x["hours_delta"] == pytest.approx(1700 * (0.64 - 0.80)) and x["var_prev_pp"] == pytest.approx(-16.0)
    assert y["hours_delta"] == pytest.approx(200 * (0.76 - 0.95))
    assert cp["category"]["category"] == "S&U"  # the non-chargeable time that absorbed the hours
    assert cp["category"]["diff_pp"] == pytest.approx((1 - 0.8 * 1550 / 1900 - (1 - 1550 / 1900)) * 100)


def test_action_text_uses_the_previous_cut_wording():
    cur, prev = cuts(0.8)
    a = by_key(evaluate(cur, "PTD", cfg(PREV_RULE), previous=prev))[("service", "A")]
    assert a["action"].startswith("[prev] A: cae -16,3 pp (65,3 % frente a 81,6 %); mayor caída: X (-16,0 pp, -272,0 h)")
    assert "el tiempo de S&U sube 16,3 pp" in a["action"]


def test_rule_is_reported_as_not_evaluated_without_a_previous_cut():
    cur, _ = cuts(0.8)
    r = evaluate(cur, "PTD", cfg(PREV_RULE))
    assert r["alerts"] == [] and r["summary"]["previous_as_of"] is None
    assert r["summary"]["rules_not_evaluated"] == {"chg-vs-prev-cut": "no previous cut"}


def test_an_improvement_is_never_an_alert():
    cur, prev = cuts(1.0, prev_scale=0.8)
    r = evaluate(cur, "PTD", cfg(PREV_RULE), previous=prev)
    assert r["alerts"] == [] and r["summary"]["evaluated"] > 0


def test_small_nodes_are_skipped():
    cur, prev = cuts(0.8)
    r = evaluate(cur, "PTD", cfg({**PREV_RULE, "min_fte": 25}), previous=prev)
    assert r["alerts"] == [] and r["summary"]["skipped"]["small"] >= 1


def test_merged_alert_keeps_every_rules_own_text():
    cur, prev = cuts(0.8)
    goal = rule(alerta=-3.0, revisar=-1.0)
    r = evaluate(cur, "PTD", cfg(goal, PREV_RULE), previous=prev)
    a = by_key(r)[("service", "A")]
    assert sorted(h["rule"] for h in a["hits"]) == ["chg-vs-goal", "chg-vs-prev-cut"]
    texts = {h["rule"]: h["action"] for h in a["hits"]}
    assert texts["chg-vs-prev-cut"].startswith("[prev] A") and texts["chg-vs-goal"].startswith("[chg-vs-goal] A")
    assert a["cause_prev"] is not None and a["cause"] is not None
    json.dumps(r, allow_nan=False)


def test_qtd_uses_its_own_period_hours():
    cur, prev = cuts(0.8)
    a = by_key(evaluate(cur, "QTD", cfg(PREV_RULE), previous=prev))[("service", "A")]
    assert a["hits"][0]["value"] == pytest.approx((0.8 * 1550 / 1900 - 1550 / 1900) * 100)  # QTD hours scale the same way
    assert a["period"] == "QTD"


def test_repository_finds_the_cut_before(syn_two_cuts):
    assert syn_two_cuts.get_previous().load_id == "b" * 12  # current = 15/11, the one before is 31/10
    assert syn_two_cuts.get_previous("b" * 12) is None  # the first cut has none
    assert syn_two_cuts.get_previous("nope") is None


def test_api_passes_the_previous_cut_automatically(syn_two_cuts):
    c = TestClient(create_app(syn_two_cuts))
    now = c.get("/api/cargable/alerts", params={"period": "PTD"}).json()
    assert now["summary"]["previous_as_of"] == "2026-10-31" and now["summary"]["rules_not_evaluated"] == {}
    first = c.get("/api/cargable/alerts", params={"period": "PTD", "as_of": "2026-10-31"}).json()
    assert first["summary"]["previous_as_of"] is None
    assert first["summary"]["rules_not_evaluated"] == {"chg-vs-prev-cut": "no previous cut"}
