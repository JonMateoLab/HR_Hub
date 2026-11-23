"""Round 3, P10 (qset 2026-10-28): «sin pequeñas cuentas» asked on turn 1 means the figure WITHOUT the bucket (S095 planned
Sub-Ind = 0, the inverse; S180/S192 were hidden as unverified). The expected figures are the engine's (qset).

TRACE: REQ FR-11 (TDS §7); K-074; ADR-0018, ADR-0025; qset TRIAGE P10 (S095 S180 S181 S182 S192)
"""

from __future__ import annotations

import pytest

from app.agents.consulta.v2 import rules as R
from app.agents.consulta.v2.adapter import EngineDataAccess
from tests.consulta.v2_bank import ask


@pytest.mark.parametrize(
    "q",
    [
        "% de Revenue de cada Sub-CG sobre el total, sin contar pequeñas cuentas",
        "Revenue total sin pequeñas cuentas",
        "Sales vs plan quitando las pequeñas cuentas",
        "GILC sin las pequeñas cuentas",
        "Revenue excluyendo las pequeñas cuentas",
    ],
)
def test_the_exclusion_is_recognised(q):
    assert R.excludes_small_accounts(q)


@pytest.mark.parametrize("q", ["Separa las pequeñas cuentas", "¿Qué son las pequeñas cuentas?", "Revenue de las pequeñas cuentas"])
def test_other_small_account_questions_are_not_an_exclusion(q):
    assert not R.excludes_small_accounts(q)


def test_the_share_of_the_gap_question_is_the_bridge():
    assert R.asks_small_share_of_gap("¿Cuánto de la desviación de Revenue vs plan son pequeñas cuentas?")


@pytest.fixture(scope="module")
def access(real_tools):
    return EngineDataAccess(real_tools)


@pytest.mark.data
@pytest.mark.parametrize(
    "q,plan,must",
    [
        (
            "Revenue total sin pequeñas cuentas",
            {"intent": "composicion", "metrics": ["Revenue"], "group_by": ["Sub-CG"], "perimeter": {"filters": {}}},  # the baseline plan
            ["67.754,19 k$", "sin pequeñas cuentas"],
        ),
        (
            "Sales vs plan quitando las pequeñas cuentas",
            {"intent": "valor", "metrics": ["Sales", "Sales Plan", "Sales B/(W) Plan"], "perimeter": {"filters": {}}},
            ["−11.345,97 k$", "sin pequeñas cuentas"],
        ),
        (
            "GILC sin las pequeñas cuentas",
            {"intent": "valor", "metrics": ["Rev GILC%"], "perimeter": {"filters": {}}},
            ["−0,24 %", "sin pequeñas cuentas"],
        ),
        (
            "% de Revenue de cada Sub-CG sobre el total, sin contar pequeñas cuentas",
            {"intent": "composicion", "metrics": ["Revenue"], "group_by": ["Sub-CG"], "perimeter": {"filters": {"Sub-Ind": "0"}}},
            ["36,24 %", "18,81 %", "sin pequeñas cuentas"],  # Top Client, CGS over 67.754,19 k$
        ),
        (
            "¿Cuánto de la desviación de Revenue vs plan son pequeñas cuentas?",
            {"intent": "valor", "metrics": ["Revenue", "Revenue Plan", "Revenue B/(W) Plan"], "perimeter": {"filters": {"Sub-CG": "0"}}},
            ["−5.072,19 k$", "−300,09 k$", "−5.372,28 k$"],
        ),
    ],
)
def test_the_figure_without_the_small_accounts_bucket(access, tmp_path, q, plan, must):
    res, _ = ask(q, access, tmp_path, plan)
    assert res.verified, res.meta["reasons"]
    for m in must:
        assert m in res.answer_md, (m, res.answer_md[:400])
    assert "Sub-Ind=0" not in res.answer_md and "(Sub-Ind = 0)" not in res.answer_md
