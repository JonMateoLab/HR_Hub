"""Round 5 (qset 2026-10-29), alertas / acciones / ambigua: severity filter (M15.T2), disabled LFY margin rule (S147), «los clientes pequeños» (S347),
scope assumption of «¿cómo va?» (S257, S133).

TRACE: REQ FR-09, FR-11; ADR-0025; qset round 5 (M15 S147 S347 S257 S133)
"""

from __future__ import annotations

import pytest

from app.agents.consulta.v2 import guards as G
from app.agents.consulta.v2 import rules as R
from app.agents.consulta.v2 import semcheck as SC
from app.agents.consulta.v2.adapter import EngineDataAccess
from app.agents.consulta.v2.thresholds import threshold_answer
from app.analysis.contracts import Plan
from tests.consulta.v2_bank import ask


@pytest.fixture(scope="module")
def access(real_tools):
    return EngineDataAccess(real_tools)


def test_severity_in():
    assert R.severity_in("solo las de severidad ALERTA") == "ALERTA" and R.severity_in("solo las que están en REVISAR") == "REVISAR"
    assert R.severity_in("¿qué alertas hay?") is None and R.severity_in("alertas de severidad media") is None


def test_ambiguous_small_clients():
    assert G.is_ambiguous_small_clients("los clientes pequeños, ¿cuánto suman?")
    assert not G.is_ambiguous_small_clients("¿cuánto suman las pequeñas cuentas?")


def test_scopeless_status():
    assert R.is_scopeless_status("¿cómo va?") and R.is_scopeless_status("estoy perdido, qué hago")
    assert not R.is_scopeless_status("¿cómo va LS?")


def test_s147_lfy_margin_alert_is_the_disabled_rule():
    md = threshold_answer("¿Hay alguna alerta de CCI% vs año pasado?")
    assert md and "sin umbral" in md and "LFY" in md and "desactivada" in md


def test_verifier_severity():
    plan = Plan.model_validate({"intent": "alertas", "perimeter": {"filters": {}}})
    assert SC.severity_reasons("solo las de severidad ALERTA", plan, "x")
    ok = plan.model_copy(update={"severity": "ALERTA"})
    assert SC.severity_reasons("solo las de severidad ALERTA", ok, "ALERTA · Sales en LS: −5.678,29 k$") == []
    assert SC.severity_reasons("solo las de severidad ALERTA", ok, "REVISAR · Missing Rev en JMP: 477,20 k$")


@pytest.mark.data
def test_m15_t2_only_the_alerts_of_severity_alerta(access, tmp_path):
    h = [("¿qué alertas hay?", "x", Plan.model_validate({"intent": "alertas", "perimeter": {"filters": {}}}).model_dump())]
    res, _ = ask("solo las de severidad ALERTA", access, tmp_path, {"intent": "alertas", "perimeter": {"filters": {}}, "follow_up_of": "¿qué alertas hay?"}, h)
    assert res.verified, res.meta["reasons"]
    assert res.meta["plan"]["severity"] == "ALERTA" and "25" in res.answer_md and "REVISAR ·" not in res.answer_md


def test_s347_asks_and_s257_states_its_assumption(tmp_path):
    res, cli = ask("los clientes pequeños, ¿cuánto suman?", None, tmp_path)
    assert res.verified and "tres cosas" in res.answer_md and cli.calls == []


@pytest.mark.data
def test_s257_how_is_it_going_states_the_whole_close(access, tmp_path):
    plan = {"intent": "valor", "metrics": ["Revenue", "Revenue Plan", "Revenue B/(W) Plan"], "perimeter": {"filters": {}}}
    res, _ = ask("¿cómo va?", access, tmp_path, plan)
    assert res.verified and "Asumo el cierre completo" in res.answer_md
