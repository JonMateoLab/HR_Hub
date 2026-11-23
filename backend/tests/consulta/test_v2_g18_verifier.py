"""g18 verifier hardening: the 5 answers the independent evaluation (2026-10-28) accepted as «verified» although they
were wrong are fixtures here (tests/consulta/fixtures/indep_failures.json, verbatim from the evaluation's
results.jsonl). Each must now be rejected. Pure checks run on synthetic data; the engine-backed ones are `data`.

TRACE: REQ FR-11, FR-13 (TDS §7, §12); NFR-07; ADR-0006, ADR-0025; independent evaluation g18
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.agents.consulta.v2 import semcheck as SC
from app.agents.consulta.v2.adapter import EngineDataAccess
from app.analysis.contracts import Plan

FIX = json.loads((Path(__file__).parent / "fixtures" / "indep_failures.json").read_text(encoding="utf-8"))


def _plan(case: str) -> Plan:
    return Plan.model_validate(FIX[case]["plan"])


def _check(case: str, data=None, history=None) -> list[str]:
    f = FIX[case]
    return SC.check(f["question"], _plan(case), f["answer_md"], data, history)


def test_all_five_were_accepted_by_the_old_verifier():
    assert {k: v["verified_then"] for k, v in FIX.items()} == dict.fromkeys(FIX, True)


def test_q03_absurd_pp_and_wrong_metric_are_rejected():
    reasons = _check("Q03")
    assert any("implausible" in r for r in reasons)  # −2.734.674,19 pp on a tiny base
    assert any(
        "no es la que pide la pregunta" in r for r in reasons
    )  # CCI% pp for a Revenue / clients question


def test_c1_2_last_year_follow_up_is_never_another_period():
    reasons = _check("C1.2", history=[("¿Cómo va el Revenue de Top Client frente al plan?", "x")])
    assert any("¿y el año pasado?" in r for r in reasons)


def test_q07_an_action_question_is_never_out_of_scope():
    assert any("acciones" in r for r in _check("Q07"))


def test_magnitude_bounds():
    assert SC.magnitude_reasons("Subió **150,00 pp**") and SC.magnitude_reasons("Creció **7.697,80 %**")
    assert not SC.magnitude_reasons("Cerró en **−8,00 pp** y **1.610,00 k€**", {"k€": 70000.0})
    assert SC.magnitude_reasons("Cerró en **99.000,00 k$**", {"k$": 70000.0})


def test_key_token_matching_survives_short_names():
    assert SC._names("Entre ellos, Corte Inglés cae", "CORTE INGLES S.A., E")
    assert SC._names("Ferrovial", "GRUPO FERROVIAL, S.A")
    assert not SC._names("Amadeus", "GRUPO FERROVIAL, S.A")


# ---------------------------------------------------------------- engine-backed
pytestmark_data = pytest.mark.data


@pytest.fixture(scope="module")
def access(real_tools):
    return EngineDataAccess(real_tools)


@pytest.mark.data
def test_q11_a_list_that_omits_rows_meeting_the_condition_is_rejected(access):
    reasons = _check("Q11", access)
    assert any("omite" in r and "condición" in r for r in reasons)


@pytest.mark.data
def test_c4_3_a_wrong_leader_claim_is_rejected(access):
    reasons = _check("C4.3", access)
    assert any("Consumer" in r and "mayor" in r for r in reasons)


@pytest.mark.data
def test_a_correct_threshold_answer_passes(access):
    """The engine's own set, named in full with its count, passes (the check is not a blanket reject)."""
    from app.agents.consulta.v2.planner import validate_plan
    from app.analysis.analyzer import analyze
    from app.analysis.requester import gather

    q = FIX["Q11"]["question"]
    plan = validate_plan({"intent": "ranking_desviacion", "metrics": ["B2B"],
                          "perimeter": {"filters": {"Sub-CG": "Top Client"}}, "group_by": ["Master Client Level 1 Name"]}, q, access)  # fmt: skip
    f = next(x for x in analyze(gather(plan, access)) if x.kind == "ranking")
    good = f.text_hint
    assert SC.check(q, plan, good, access) == []


def test_a_lfy_follow_up_on_the_margin_is_not_a_metric_mismatch():
    plan = Plan(intent="valor", metrics=["CCI%", "CCI% LFY", "CCI% B/(W) LFY"])
    assert SC.plan_reasons("¿y frente al año pasado?", plan, True) == []
    # the same plan for a fresh Revenue / clients question IS rejected (Q03)
    assert SC.plan_reasons("Los clientes con más desviación respecto al año pasado", plan, True)
