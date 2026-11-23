"""Round 3, P13 (qset 2026-10-28): verified answers that conclude what the figures do not support. S253 «BD sin
desviación» (BD Plan = 0), S172 «el backlog supera con holgura el plan» (annual stock vs the plan of the month), S146
«no hay alerta de coherencia» (the bw-coherence control is listed by the engine).

TRACE: REQ FR-11, FR-13; ADR-0006; ISSUE-012, ISSUE-015; qset TRIAGE P13 (S253 S172 S146)
"""

from __future__ import annotations

import pytest

from app.agents.consulta.v2 import semcheck as SC
from app.agents.consulta.v2.adapter import EngineDataAccess
from app.analysis.contracts import Finding, Plan
from tests.consulta.v2_bank import ask


@pytest.fixture(scope="module")
def access(real_tools):
    return EngineDataAccess(real_tools)


@pytest.mark.data
def test_s253_bd_without_plan_is_sin_plan_de_bd_not_sin_desviacion(access, tmp_path):
    plan = {"intent": "valor", "metrics": ["BD B/(W) Plan"], "perimeter": {"filters": {}}}
    res, cli = ask("¿Cómo va BD frente a plan?", access, tmp_path, plan)
    assert res.verified, res.meta["reasons"]
    assert "Sin plan de BD" in res.answer_md and "no es «sin desviación»" in res.answer_md
    assert "es decir, sin desviación" not in res.answer_md
    assert cli.calls == ["planner"]  # the sentence is the engine's: no writer


@pytest.mark.data
def test_s253_the_baseline_answer_is_rejected(access):
    f = Finding(id="H1", kind="significance", facts=[], text_hint="x", data={"no_bd_plan": True})
    p = Plan.model_validate({"intent": "valor", "metrics": ["BD B/(W) Plan"]})
    bad = "BD B/(W) Plan en Sep FY27 queda en **0,00 k€**, es decir, sin desviación frente al plan."
    assert SC.conclusion_reasons("¿Cómo va BD frente a plan?", p, bad, [f])
    assert not SC.conclusion_reasons("¿Cómo va BD frente a plan?", p, "Sin plan de BD: BD Plan vale 0,00 k€.", [f])


@pytest.mark.data
def test_s172_annual_backlog_is_not_covered_by_the_monthly_plan(access, tmp_path):
    plan = {"intent": "valor", "metrics": ["Current FY Backlog", "Revenue", "Revenue Plan", "Revenue B/(W) Plan"],
            "perimeter": {"filters": {}}}  # fmt: skip
    res, _ = ask("¿El backlog cubre el plan de Revenue del año?", access, tmp_path, plan)
    assert res.verified, res.meta["reasons"]
    assert "no se puede calcular si el backlog cubre el plan del año" in res.answer_md
    assert "448.714,81 k$" in res.answer_md and "73.863,60 k$" in res.answer_md
    assert "holgura" not in res.answer_md


def test_s172_the_baseline_answer_is_rejected():
    p = Plan.model_validate({"intent": "valor", "metrics": ["Current FY Backlog", "Revenue Plan"]})
    bad = "El Current FY Backlog es de **448.714,81 k$**, frente a un plan de Revenue de **73.863,60 k$**, así que el backlog supera con holgura el plan."
    assert SC.conclusion_reasons("¿El backlog cubre el plan de Revenue del año?", p, bad, [])
    ok = "Con este extracto no se puede calcular si el backlog cubre el plan del año: trae el plan del mes."
    assert not SC.conclusion_reasons("¿El backlog cubre el plan de Revenue del año?", p, ok, [])


@pytest.mark.data
def test_s146_the_coherence_control_is_listed_and_not_denied(access, tmp_path):
    plan = {"intent": "alertas", "perimeter": {"filters": {}}}
    res, _ = ask("¿Hay alerta de coherencia entre B/(W) Operations y estándar?", access, tmp_path, plan)
    assert res.verified, res.meta["reasons"]
    for must in ("−5.372,28 k$", "−5.284,67 k$"):
        assert must in res.answer_md, must
    assert "no hay ninguna" not in res.answer_md.lower()


def test_s146_the_baseline_denial_is_rejected():
    f = Finding(id="H1", kind="alert_summary", facts=[], text_hint="x", data={"controls": 1})
    p = Plan.model_validate({"intent": "alertas"})
    bad = "Entre las alertas que detalla el paquete no hay ninguna de coherencia entre B/(W) Operations y estándar."
    assert SC.conclusion_reasons("¿Hay alerta de coherencia?", p, bad, [f])
