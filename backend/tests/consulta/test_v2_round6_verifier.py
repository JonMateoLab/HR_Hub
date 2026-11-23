"""Round 6, P8 (qset2 design half S043, S053, S126; Grifols B2B): the plausibility check rejected TRUE answers. The
bound is now the data's own range (whole close, and the engine's own value for the asked metric in the asked
perimeter), and the bank grade counts UNVERIFIED on answerable cases (false rejections).

TRACE: REQ FR-11 (TDS §7); ADR-0025; qset2 TRIAGE P8
"""

from __future__ import annotations

import pytest

from app.agents.consulta.v2 import semcheck as SC
from app.agents.consulta.v2.adapter import EngineDataAccess
from tests.consulta.v2_bank import ask


def test_a_figure_the_engine_produced_is_not_implausible():
    assert SC.magnitude_reasons("B2B de GRIFOLS: **2.221,14 %**")  # no range knowledge: still flagged
    assert not SC.magnitude_reasons("B2B de GRIFOLS: **2.221,14 %**", None, {22.21, 2221.14})
    assert SC.magnitude_reasons("Subió **7.697,80 %**", None, {22.21, 2221.14})  # not the engine's value
    comp = [{"type": "kpi", "value": {"value": 2221.14, "unit": "%", "display": "2.221,14 %"}}]
    assert SC.component_magnitude_reasons(comp) and not SC.component_magnitude_reasons(comp, None, {2221.14})


@pytest.fixture(scope="module")
def access(real_tools):
    return EngineDataAccess(real_tools)


@pytest.mark.data
def test_close_wide_range_bounds_money_of_a_client_without_revenue(access):
    from app.analysis.contracts import Plan

    plan = Plan.model_validate(
        {"intent": "valor", "metrics": ["Missing Revenues"], "perimeter": {"filters": {"Master Client Level 1 Name": "ADECCO"}}}
    )
    assert SC.perimeter_bounds(plan, access)["k$"] > 1000.0  # the perimeter alone had 0


@pytest.mark.data
@pytest.mark.parametrize(
    "q,plan,figure",
    [
        ("adecco: missing rev", {"intent": "valor", "metrics": ["Missing Revenues"], "perimeter": {"filters": {"Master Client Level 1 Name": "ADECCO"}}}, "20,00 k$"),
        ("b2b de grifols", {"intent": "valor", "metrics": ["B2B"], "perimeter": {"filters": {"Master Client Level 1 Name": "GRIFOLS"}}}, "2.221,14 %"),
    ],
)
def test_true_entity_lookups_are_verified(access, tmp_path, q, plan, figure):
    res, _ = ask(q, access, tmp_path, plan)
    assert res.verified, res.meta["reasons"]
    assert figure in res.answer_md


def test_bank_grade_counts_false_rejections():
    from evals.consulta.bank import grade

    case = {"id": "X", "persona": "p", "type": "t", "spec": {"behaviour": "answer", "output": "scalar"}}
    row = {"id": "X", "answer_md": "No he podido verificar esta respuesta con el motor.", "verified": False}
    assert grade.grade_case(case, {}, row, [])["false_rejection"] is True

