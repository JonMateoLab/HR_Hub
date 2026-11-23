"""Round 3, P9 (qset 2026-10-28): alerts and acciones are scoped to the entity named (block, Sub-CG, Mid Market,
client), the count is the entity's own, case-insensitive block codes, a follow-up «¿alertas?» keeps the block.

TRACE: REQ FR-09, FR-11; ADR-0025; qset TRIAGE P9 (S148 S139 S120 S128 M35.T2-T4)
"""

from __future__ import annotations

import pytest

from app.agents.consulta.v2.adapter import EngineDataAccess
from tests.consulta.v2_bank import ask


@pytest.fixture(scope="module")
def access(real_tools):
    return EngineDataAccess(real_tools)


@pytest.mark.data
def test_s148_alerts_of_block_ag_are_ag_own_and_ag_has_none(access, tmp_path):
    plan = {"intent": "alertas", "perimeter": {"block": "AG", "filters": {"Sub-Ind": ["AUTO SUPP", "A&D"]}}}
    res, _ = ask("alertas de mi bloque AG", access, tmp_path, plan)
    assert res.verified, res.meta["reasons"]
    assert "36" not in res.answer_md and "30.070,65" not in res.answer_md
    assert "sin alertas" in res.answer_md.lower()
    assert "Responsable AG" in res.answer_md


@pytest.mark.data
def test_s139_airbus_alerts_are_not_the_close_s(access, tmp_path):
    plan = {"intent": "alertas", "perimeter": {"filters": {"Sub-Ind": "Airbus"}}}
    res, _ = ask("¿Qué alertas tiene Airbus?", access, tmp_path, plan)
    assert res.verified, res.meta["reasons"]
    assert "36" not in res.answer_md


@pytest.mark.data
def test_alerts_of_jmp_are_the_blocks_not_the_close_s(access, tmp_path):
    plan = {"intent": "alertas", "perimeter": {"block": "JMP"}}
    res, _ = ask("alertas de JMP", access, tmp_path, plan)
    assert res.verified, res.meta["reasons"]
    assert "Responsable JMP" in res.answer_md and "36" not in res.answer_md and "1 alertas" not in res.answer_md


def _hist(access, q, **raw):
    from app.agents.consulta.v2.planner import validate_plan

    plan = validate_plan({"perimeter": {"filters": {}}, **raw}, q, access)
    return [(q, "x", plan.model_dump())]


@pytest.mark.data
def test_s120_lowercase_block_code_scopes_the_actions(access, tmp_path):
    res, cli = ask("jmp qué persigo esta semana", access, tmp_path)
    assert res.verified, res.meta["reasons"]
    assert res.meta["plan"]["perimeter"]["block"] == "JMP"
    assert "Responsable JMP" in res.answer_md and "477,20 k$" in res.answer_md
    assert "30.070,65" not in res.answer_md  # the close's small-accounts alert is not JMP's


@pytest.mark.data
def test_s128_mm_is_mid_market_and_brings_its_own_alerts(access, tmp_path):
    res, _ = ask("MM: dime en qué centrarme esta semana", access, tmp_path)
    assert res.verified, res.meta["reasons"]
    assert res.meta["plan"]["perimeter"]["filters"] == {"Segment": "MM-PRD"}
    assert "OEMs" in res.answer_md and "Transportation" in res.answer_md
    assert "30.070,65" not in res.answer_md  # the close's small-accounts alert is not Mid Market's


@pytest.mark.data
def test_m35_alerts_and_actions_follow_the_block_of_the_previous_answer(access, tmp_path):
    h = _hist(access, "bloque AG: revenue", intent="valor", metrics=["Revenue"], perimeter={"block": "AG"})
    res, _ = ask("¿alertas?", access, tmp_path, None, h)
    assert res.verified, res.meta["reasons"]
    assert res.meta["plan"]["perimeter"]["block"] == "AG"
    assert "sin alertas" in res.answer_md.lower() and "36" not in res.answer_md
    res, _ = ask("¿y qué hago entonces?", access, tmp_path, None, h)
    assert res.meta["plan"]["perimeter"]["block"] == "AG"
    assert "AIRBUS" not in res.answer_md and "30.070,65" not in res.answer_md
    res, _ = ask("¿y su Missing Rev?", access, tmp_path, None, h)
    assert res.meta["plan"]["perimeter"]["block"] == "AG"
    assert "AIRBUS" not in res.answer_md


@pytest.mark.data
def test_m15_t2_severity_alerta_counts_the_alerta_ones_not_zero(access, tmp_path):
    plan = {"intent": "alertas", "level": "ALERTA", "perimeter": {"filters": {}}}
    res, _ = ask("solo las de severidad ALERTA", access, tmp_path, plan)
    assert res.verified, res.meta["reasons"]
    assert "**0**" not in res.answer_md and "0 alertas" not in res.answer_md
    assert "25" in res.answer_md


@pytest.mark.data
def test_whole_close_actions_count_every_alert_not_the_listed_15(access, tmp_path):
    res, _ = ask("¿Qué debería hacer esta semana?", access, tmp_path)
    assert res.verified, res.meta["reasons"]
    n = len(access.scoped_alerts({})[0])
    assert n > 15 and f"{n} alertas activas" in res.answer_md


@pytest.mark.parametrize(
    "q,code",
    [
        ("jmp qué persigo esta semana", "JMP"),
        ("AM, dime en qué centrarme", "AM"),
        ("¿qué hago en ns?", "NS"),
        ("qué hago en NS", "NS"),
        ("qué persigo esta semana", None),
        ("dime mo y ns hoy", None),  # a lowercase code in the middle of a sentence is never a block
    ],
)
def test_block_codes_are_case_insensitive_where_they_cannot_be_a_word(q, code):
    from app.agents.consulta.v2 import blocks as B

    assert B.code_token_in(q) == code
