"""Round 4, P6 (qset 2026-10-28): Missing Rev details. «¿Y el Missing CCI?» is answerable (= Missing Rev, 100 % margin); the
tracking questions («¿es recuperable?», «¿cuándo se recupera?») are answered from the tracking fields or say they are empty;
«¿en qué contrato?» is an honest no (the rows carry no Contract Name).

TRACE: REQ FR-08, FR-11 (TDS §7, §8); K-060; ADR-0025; qset TRIAGE P6 (S156 S161 M22 M40)
"""

from __future__ import annotations

import pytest

from app.agents.consulta.v2 import missing_rev as MRV
from app.agents.consulta.v2.adapter import EngineDataAccess
from app.analysis.contracts import Plan
from tests.consulta.v2_bank import ask


@pytest.mark.parametrize(
    "q,kind",
    [("¿Cuándo se va a recuperar el Missing Rev de Airbus? ¿es recuperable?", "tracking"), ("¿es recuperable?", None), ("¿en qué contrato?", None),
     ("¿cuánto Missing Rev tiene exactamente?", None), ("clientes con más de 100 k$ de Missing Rev", None), ("fecha prevista del Missing Rev", "tracking"),
     ("¿qué contrato tiene el Missing Rev de Airbus?", "contract")],
)
def test_question_kinds_without_conversation(q, kind):
    assert MRV.asks_missing_tracking(q) == kind


@pytest.fixture(scope="module")
def access(real_tools):
    return EngineDataAccess(real_tools)


def _hist(access, q, raw):
    return [(q, "x", Plan.model_validate(raw).model_dump())]


@pytest.mark.data
def test_s156_missing_cci_is_answered_and_says_it_equals_missing_rev(access, tmp_path):
    plan = {"intent": "valor", "metrics": ["Missing CCI"], "perimeter": {"filters": {}}}
    res, _ = ask("¿Y el Missing CCI?", access, tmp_path, plan)
    assert res.verified, res.meta["reasons"]
    assert "1.253,61 k$" in res.answer_md and "100 %" in res.answer_md and "Missing Rev" in res.answer_md


@pytest.mark.data
def test_s161_recoverability_and_date_of_airbus_missing_rev_are_the_empty_tracking_fields(access, tmp_path):
    res, cli = ask("¿Cuándo se va a recuperar el Missing Rev de Airbus? ¿es recuperable?", access, tmp_path, None)
    assert res.verified and cli.calls == [], res.meta["reasons"]
    assert "seguimiento" in res.answer_md and "AIRBUS GROUP" in res.answer_md and "sin rellenar" in res.answer_md
    assert "Sin fuente" not in res.answer_md


@pytest.mark.data
def test_m22_t4_is_recuperable_follows_the_client_of_the_conversation(access, tmp_path):
    hist = _hist(access, "¿en qué service group está?", {"intent": "valor", "metrics": ["Missing Revenues"], "group_by": ["Service Group"],
                 "perimeter": {"filters": {"Master Client Level 1 Name": "AIRBUS GROUP"}}})  # fmt: skip
    res, cli = ask("¿es recuperable?", access, tmp_path, None, hist)
    assert res.verified and cli.calls == [], res.meta["reasons"]
    assert "seguimiento" in res.answer_md and "AIRBUS GROUP" in res.answer_md


@pytest.mark.data
def test_m40_t4_in_which_contract_is_an_honest_no_with_the_row_keys(access, tmp_path):
    hist = _hist(access, "¿cuánto Missing Rev tiene exactamente?", {"intent": "valor", "metrics": ["Missing Revenues"],
                 "perimeter": {"filters": {"Master Client Level 1 Name": "AIRBUS GROUP"}}})  # fmt: skip
    res, cli = ask("¿en qué contrato?", access, tmp_path, None, hist)
    assert res.verified and cli.calls == [], res.meta["reasons"]
    assert "no traen Contract Name" in res.answer_md and "AIRBUS GROUP" in res.answer_md and "Service Group" in res.answer_md


@pytest.mark.data
def test_filled_tracking_is_quoted_not_estimated(access, monkeypatch, tmp_path):
    from app.api import missing_rev as MR

    rows = access.missing_rows()
    airbus = next(r for r in rows if r.client == "AIRBUS GROUP")
    filled = airbus.model_copy(update={"recoverability": "parcial", "date": "2026-11-15", "comment": "pendiente de PO"})
    monkeypatch.setattr(access, "missing_rows", lambda: [filled, *[r for r in rows if r is not airbus]])
    res, _ = ask("¿es recuperable el Missing Rev de Airbus?", access, tmp_path, None)
    assert "parcial" in res.answer_md and "2026-11-15" in res.answer_md and "pendiente de PO" in res.answer_md
    assert MR  # imported for the intent of the test: the same row model the page uses


@pytest.mark.parametrize(
    "q,yes",
    [("¿cuánto Missing Rev tiene exactamente?", True), ("¿cuánto tiene?", True), ("¿y su Revenue?", True), ("Missing Rev total", False),
     ("¿cuánto Missing Rev tiene el cierre?", False), ("¿cuánto tiene cada cliente?", False), ("clientes con más de 100 k$ de Missing Rev", False)],
)
def test_refers_to_previous(q, yes):
    from app.agents.consulta.v2 import rules as R

    assert R.refers_to_previous(q) is yes


@pytest.mark.data
def test_m40_t3_how_much_exactly_keeps_the_perimeter_the_conversation_was_on(access, tmp_path):
    hist = _hist(access, "¿y Airbus?", {"intent": "alertas", "perimeter": {"filters": {"Sub-Ind": "Airbus"}}})  # the real T2 plan
    plan = {"intent": "valor", "metrics": ["Missing Revenues"], "perimeter": {"filters": {}}}  # what Haiku planned: the perimeter was lost
    res, _ = ask("¿cuánto Missing Rev tiene exactamente?", access, tmp_path, plan, hist)
    assert res.verified, res.meta["reasons"]
    assert "385,00 k$" in res.answer_md and "1.253,61" not in res.answer_md


@pytest.mark.data
def test_m40_t4_real_history_is_the_sub_ind_airbus_perimeter(access, tmp_path):
    hist = _hist(access, "¿cuánto Missing Rev tiene exactamente?", {"intent": "valor", "metrics": ["Missing Revenues"], "perimeter": {"filters": {"Sub-Ind": "Airbus"}}})
    res, _ = ask("¿en qué contrato?", access, tmp_path, None, hist)
    assert "Sub-Ind Airbus" in res.answer_md and "no traen Contract Name" in res.answer_md
