"""Round 5 (qset 2026-10-29): S219 «LS vs I&S en GILC de revenue» compared the Revenue LEVELS (9.321,82 vs 2.904,44 k$); S200 «BD total y
BD% sobre revenue» answered «sin plan de BD» and never showed BD nor BD% Rev.

TRACE: REQ FR-11 (TDS §7); ADR-0025; qset round 5 (S219 S200 S253)
"""

from __future__ import annotations

import pytest

from app.agents.consulta.v2 import pairs
from app.agents.consulta.v2 import semcheck as SC
from app.agents.consulta.v2.adapter import EngineDataAccess
from app.analysis.contracts import Plan
from tests.consulta.v2_bank import ask


@pytest.fixture(scope="module")
def access(real_tools):
    return EngineDataAccess(real_tools)


def test_pair_on_gilc_compares_the_rate():
    assert pairs.pair_metrics("LS vs I&S en GILC de revenue") == ["Rev GILC%"]
    assert pairs.pair_metrics("Airbus vs Amadeus en GILC de sales") == ["Sales GILC%"]
    assert pairs.pair_metrics("LS vs I&S en Revenue") == ["Revenue B/(W) Plan"] or pairs.pair_metrics("LS vs I&S en Revenue")


def test_verifier_rejects_a_gilc_question_answered_with_levels():
    plan = Plan.model_validate({"intent": "comparacion", "metrics": ["Revenue"], "perimeter": {"filters": {}}})
    assert SC.identity_reasons("LS vs I&S en GILC de revenue", plan, "Revenue: LS 9.321,82 k$")
    ok = plan.model_copy(update={"metrics": ["Rev GILC%"]})
    assert SC.identity_reasons("LS vs I&S en GILC de revenue", ok, "x") == []


@pytest.mark.data
def test_s219_ls_vs_is_gilc(access, tmp_path):
    bad = {"intent": "comparacion", "metrics": ["Revenue"], "versus": [{"filters": {"Sub-CG": "LS"}}, {"filters": {"Sub-CG": "I&S"}}]}
    res, _ = ask("LS vs I&S en GILC de revenue", access, tmp_path, bad)
    assert res.verified, res.meta["reasons"]
    assert "13,10" in res.answer_md and "22,07" in res.answer_md and "%" in res.answer_md


def test_bd_plan_is_not_added_to_a_question_without_plan_words():
    from app.agents.consulta.v2 import rules as R

    assert R.fix_metrics("BD total y BD% sobre revenue", ["BD B/(W) Plan", "Business Development", "BD% Rev"]) == ["Business Development", "BD% Rev"]
    assert "BD B/(W) Plan" in R.fix_metrics("BD total frente al plan", ["BD B/(W) Plan", "Business Development"])


def test_verifier_rejects_the_no_bd_plan_sentence_that_hides_the_asked_bd():
    plan = Plan.model_validate({"intent": "valor", "metrics": ["BD B/(W) Plan", "Business Development", "BD% Rev"], "perimeter": {"filters": {}}})
    q = "BD total y BD% sobre revenue"
    assert SC.asked_figure_reasons(q, plan, "Sin plan de BD: BD Plan vale 0,00 k€ en este perímetro.", [])
    assert SC.asked_figure_reasons(q, plan.model_copy(update={"metrics": ["Business Development", "BD% Rev"]}), "BD cerró en 3.457,42 k$ (5,05 % del Revenue).", []) == []


@pytest.mark.data
def test_s200_bd_total_and_bd_pct_even_if_the_planner_adds_the_plan(access, tmp_path):
    bad = {"intent": "valor", "metrics": ["BD B/(W) Plan", "Business Development", "BD% Rev"], "perimeter": {"filters": {}}}
    res, _ = ask("BD total y BD% sobre revenue", access, tmp_path, bad)
    assert res.verified, res.meta["reasons"]
    assert "3.457,42" in res.answer_md and "5,05" in res.answer_md and "sin plan" not in res.answer_md.lower()


@pytest.mark.data
def test_s253_bd_vs_plan_is_an_honest_no_plan(access, tmp_path):
    res, _ = ask("¿Cómo va BD frente a plan?", access, tmp_path, {"intent": "valor", "metrics": ["BD B/(W) Plan"], "perimeter": {"filters": {}}})
    assert res.verified and "no hay plan de BD" in res.answer_md
