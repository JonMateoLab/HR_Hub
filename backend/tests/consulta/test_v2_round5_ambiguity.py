"""Round 5 (qset 2026-10-29), ambigua: «¿Cómo está Sanofi?» planned as «sin fuente» (a client of the close), «¿Y el año pasado?» / «¿y el margen?» as the FIRST
turn answered as another period / with figures, «ventas de este año» answered «sin dato para ese periodo» (Sep FY27 is the first month of the FY: YTD = MTD, K-075).

TRACE: REQ FR-11; ADR-0025; qset round 5 (S266 S267 S259 S268)
"""

from __future__ import annotations

import pytest

from app.agents.consulta.v2 import followup as FU
from app.agents.consulta.v2 import rules as R
from app.agents.consulta.v2.adapter import EngineDataAccess
from tests.consulta.v2_bank import ask


@pytest.fixture(scope="module")
def access(real_tools):
    return EngineDataAccess(real_tools)


@pytest.mark.parametrize("q", ["¿Y el año pasado?", "¿y por cliente?", "¿y el margen?", "sin las pequeñas cuentas", "¿en meses?", "¿y el segundo?"])
def test_bare_follow_up_shapes(q):
    assert FU.is_bare_follow_up(q)


@pytest.mark.parametrize("q", ["¿y el margen de LS?", "¿Y JMP?", "Revenue de LS", "¿Cómo va el margen?"])
def test_complete_questions_are_not_bare_follow_ups(q):
    assert not FU.is_bare_follow_up(q)


def test_this_year_is_the_loaded_close_but_a_backlog_year_is_a_metric():
    assert R.current_period_only("ventas de este año") and R.drop_current_period_words("ventas de este año") == "ventas de"
    assert not R.current_period_only("backlog del año en curso") and not R.current_period_only("Revenue del año pasado")


def test_first_turn_follow_up_asks(tmp_path):
    res, cli = ask("¿Y el año pasado?", None, tmp_path)
    assert res.verified and "continúa una respuesta anterior" in res.answer_md and cli.calls == []


@pytest.mark.data
def test_s266_a_client_planned_as_sin_fuente_is_answered(access, tmp_path):
    res, _ = ask("¿Cómo está Sanofi?", access, tmp_path, {"intent": "sin_fuente", "topic": "Sanofi"})
    assert res.verified and "3.246,19" in res.answer_md and "Sin fuente" not in res.answer_md


@pytest.mark.data
def test_s266_a_really_unknown_client_stays_sin_fuente(access, tmp_path):
    res, _ = ask("¿Cómo está Zzyzxq?", access, tmp_path, {"intent": "sin_fuente", "topic": "Zzyzxq"})
    assert "3.246" not in res.answer_md


@pytest.mark.data
def test_s268_sales_this_year_is_the_close_with_its_note(access, tmp_path):
    res, _ = ask("ventas de este año", access, tmp_path, {"intent": "valor", "metrics": ["Sales"], "perimeter": {"filters": {}}})
    assert res.verified, res.meta["reasons"]
    assert "31.116,94" in res.answer_md and "primer mes" in res.answer_md


@pytest.mark.data
def test_verifier_rejects_sin_fuente_about_a_client(access):
    from app.agents.consulta.v2 import semcheck as SC
    from app.analysis.contracts import Plan

    assert SC.sin_fuente_client_reasons(Plan(intent="sin_fuente", topic="Sanofi"), access)
    assert SC.sin_fuente_client_reasons(Plan(intent="sin_fuente", topic="pipeline"), access) == []
