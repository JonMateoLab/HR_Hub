"""Round 4, P9 (bank leftovers 2026-10-28): CG-31 «Sales B/(W) Plan estándar de SPP» asks the VALUE, and a planner that says
`definicion` for it does not turn it into the glossary text; real definitions («¿qué es…?», «cómo se calcula…») stay definitions.
(TC-23 and AD-21 are grader fixes: tests/consulta/test_bank_grade.py.)

TRACE: REQ FR-11 (TDS §7); ADR-0025, ADR-0038; bank baseline TRIAGE (CG-31, TC-23, AD-21)
"""

from __future__ import annotations

import pytest

from app.agents.consulta.v2 import rules as R
from app.agents.consulta.v2.adapter import EngineDataAccess
from tests.consulta.v2_bank import ask


@pytest.mark.parametrize(
    "q,yes",
    [("¿Qué es el Sales B/(W) Plan?", True), ("¿Cómo se calcula el CCI%?", True), ("Diferencia entre B/(W) estándar y Operations", True),
     ("explícame el GILC", True), ("¿Qué significa LFY?", True), ("Sales B/(W) Plan estándar de SPP", False), ("¿Cuál es el CCI% de LS?", False),
     ("Sales B/(W) Plan Operations de SPP", False)],
)
def test_asks_definition(q, yes):
    assert R.asks_definition(q) is yes


@pytest.fixture(scope="module")
def access(real_tools):
    return EngineDataAccess(real_tools)


@pytest.mark.data
def test_cg31_the_value_request_gets_the_value_not_the_definition(access, tmp_path):
    plan = {"intent": "definicion", "metrics": ["Sales B/(W) Plan"], "perimeter": {"filters": {}}}
    res, _ = ask("Sales B/(W) Plan estándar de SPP", access, tmp_path, plan)
    assert res.verified, res.meta["reasons"]
    assert res.meta["plan"]["intent"] == "valor" and "k$" in res.answer_md and "se define como" not in res.answer_md
    assert "−40.353,54 k$" in res.answer_md


@pytest.mark.data
def test_a_real_definition_request_keeps_the_definition_intent(access, tmp_path):
    plan = {"intent": "definicion", "metrics": ["Sales B/(W) Plan"], "perimeter": {"filters": {}}}
    res, _ = ask("¿Qué es el Sales B/(W) Plan?", access, tmp_path, plan)
    assert res.meta["plan"]["intent"] == "definicion"
