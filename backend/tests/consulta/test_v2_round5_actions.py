"""Round 5 (qset 2026-10-29), S129 «Top Clients: ¿qué atiendo ya?»: not read as an action question, answered with a KPI card and
«el cierre no trae alertas, Missing Rev ni clientes» (false denial; Top Client has 587,11 k$ of Missing Rev, Airbus first).

TRACE: REQ FR-11; ADR-0025; qset round 5 (S129)
"""

from __future__ import annotations

import pytest

from app.agents.consulta.v2 import rules as R
from app.agents.consulta.v2.adapter import EngineDataAccess
from tests.consulta.v2_bank import ask


@pytest.fixture(scope="module")
def access(real_tools):
    return EngineDataAccess(real_tools)


@pytest.mark.parametrize("q", ["Top Clients: ¿qué atiendo ya?", "¿qué gestiono primero?", "¿qué es lo más urgente?", "¿qué debo atender hoy?"])
def test_action_verbs(q):
    assert R.is_action_question(q)


@pytest.mark.data
def test_s129_top_clients_what_do_i_attend(access, tmp_path):
    bad = {"intent": "valor", "metrics": ["Revenue"], "perimeter": {"filters": {"Sub-CG": "Top Client"}}}
    res, _ = ask("Top Clients: ¿qué atiendo ya?", access, tmp_path, bad)
    assert res.verified, res.meta["reasons"]
    assert res.meta["plan"]["intent"] == "acciones"
    assert "587,11" in res.answer_md or "AIRBUS" in res.answer_md.upper()
    assert "no trae" not in res.answer_md


@pytest.mark.data
def test_verifier_rejects_the_denial_of_an_existing_missing_rev(access):
    from app.agents.consulta.v2 import semcheck as SC
    from app.analysis.contracts import Plan

    plan = Plan.model_validate({"intent": "valor", "metrics": ["Revenue"], "perimeter": {"filters": {"Sub-CG": "Top Client"}}})
    assert SC.existence_denial_reasons(plan, "El cierre no trae alertas, Missing Rev ni clientes para este perímetro.", access)
    assert SC.existence_denial_reasons(plan, "Revenue 24.550,79 k$.", access) == []
