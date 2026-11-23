"""Round 5 (qset 2026-10-29), WRONG-VERIFIED M09.T3, M19.T3, M36.T3, M36.T4: «¿cuántos meses son?» / «¿en meses?» after a
backlog answer denied the figure («ninguna cifra de meses de backlog») or dropped the derived figure. The months are the
backlog of the previous answer over the Revenue of the month; «compáralo con MedTech» keeps them for both perimeters.

TRACE: REQ FR-11 (TDS §7); ADR-0025; qset round 5 (M09 M19 M36)
"""

from __future__ import annotations

import pytest

from app.agents.consulta.v2 import rules as R
from app.agents.consulta.v2 import semcheck as SC
from app.agents.consulta.v2.adapter import EngineDataAccess
from app.analysis.contracts import Plan
from tests.consulta.v2_bank import ask


@pytest.fixture(scope="module")
def access(real_tools):
    return EngineDataAccess(real_tools)


def _h(q, raw):
    return (q, "x", Plan.model_validate(raw).model_dump())


@pytest.mark.parametrize("q", ["¿cuántos meses son?", "¿en meses?", "¿y cuántos meses de Revenue son?", "y en meses", "pásalo a meses"])
def test_months_follow_up_shapes(q):
    assert R.is_months_follow_up(q)


@pytest.mark.parametrize("q", ["¿cuántos meses faltan para el cierre?", "meses de backlog de Airbus", "¿y en Portugal?"])
def test_months_follow_up_is_not_a_content_question(q):
    assert not R.is_months_follow_up(q)


@pytest.mark.data
def test_m09_t3_months_of_the_total_backlog_just_shown(access, tmp_path):
    hist = [
        _h("Revenue de Amadeus", {"intent": "valor", "metrics": ["Revenue"], "perimeter": {"filters": {"Master Client Level 1 Name": "AMADEUS"}}}),
        _h("¿y su backlog?", {"intent": "valor", "metrics": ["Total Backlog"], "perimeter": {"filters": {"Master Client Level 1 Name": "AMADEUS"}}}),
    ]
    bad = {"intent": "valor", "metrics": ["Current FY Backlog", "Revenue"], "perimeter": {"filters": {"Master Client Level 1 Name": "AMADEUS"}}}  # the real planner
    res, cli = ask("¿cuántos meses son?", access, tmp_path, bad, hist)
    assert res.verified, res.meta["reasons"]
    assert res.meta["plan"]["derive"] == "backlog_meses" and res.meta["plan"]["metrics"] == ["Total Backlog", "Revenue"]
    assert "42,06" in res.answer_md and "ninguna cifra" not in res.answer_md and cli.calls in ([], ["writer"])


@pytest.mark.data
def test_m19_t3_months_of_a_quarter_backlog(access, tmp_path):
    hist = [
        _h("¿Cuánto pipeline hay para el Q4?", {"intent": "sin_fuente", "topic": "pipeline"}),
        _h("vale, ¿y el backlog del Q4?", {"intent": "valor", "metrics": ["Current FYQ4 Backlog"], "perimeter": {"filters": {}}}),
    ]
    res, _ = ask("¿y cuántos meses de Revenue son?", access, tmp_path, {"intent": "valor", "metrics": ["Revenue"], "perimeter": {"filters": {}}}, hist)
    assert res.verified, res.meta["reasons"]
    assert "1,26" in res.answer_md and "no incluye" not in res.answer_md


@pytest.mark.data
def test_m36_t3_t4_months_of_a_cluster_and_the_comparison_with_another(access, tmp_path):
    h1 = [_h("¿y el del año en curso?", {"intent": "valor", "metrics": ["Current FY Backlog"], "perimeter": {"filters": {"Cluster": "Pharma"}}})]
    bad = {"intent": "valor", "metrics": ["Current FY Backlog", "Revenue"], "perimeter": {"filters": {"Cluster": "Pharma"}}}
    res, _ = ask("¿en meses?", access, tmp_path, bad, h1)
    assert res.verified, res.meta["reasons"]
    assert "5,26" in res.answer_md
    h2 = [*h1, _h("¿en meses?", res.meta["plan"])]
    bad4 = {"intent": "comparacion", "metrics": ["Total Backlog"], "group_by": ["Cluster"], "perimeter": {"filters": {"Cluster": "Pharma"}}}
    res4, _ = ask("compáralo con MedTech", access, tmp_path, bad4, h2)
    assert res4.verified, res4.meta["reasons"]
    assert "MedTech" in res4.answer_md and "5,26" in res4.answer_md and "7,48" in res4.answer_md


def test_verifier_rejects_the_denial_of_months_and_a_plan_that_lost_them():
    plan = Plan.model_validate({"intent": "valor", "metrics": ["Current FY Backlog", "Revenue"], "perimeter": {"filters": {}}})
    deny = ("Los datos traen un Current FY Backlog de **33.712,19 k$** y un Revenue de **4.296,01 k$**, pero ninguna cifra de meses de "
            "backlog. Por eso no la indico: no puedo calcularla yo.")
    assert SC.denial_reasons("¿cuántos meses son?", plan, deny)
    assert SC.derive_reasons("¿cuántos meses son?", plan, "Current FY Backlog 33.712,19 k$", [("x", "y")])  # the plan lost the derive
    ok = plan.model_copy(update={"derive": "backlog_meses"})
    assert SC.derive_reasons("meses de backlog de Airbus", ok, "Meses de backlog: 7,85 (aprox.)", []) == []
    assert SC.derive_reasons("meses de backlog de Airbus", ok, "Current FY Backlog 33.712,19 k$", [])  # derived, not shown
