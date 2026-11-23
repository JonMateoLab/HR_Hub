"""P6 (bank baseline 2026-10-28): intent coverage. «Los 3 temas para el comité» is the CG Lead agenda, definitions of the
product's own words come from the glossary, «este mes» is the loaded close, an unknown client is «no lo encuentro» (with
close names) and «No he entendido» is never a verified answer.

TRACE: REQ FR-11 (TDS §7); K-074; ADR-0025; bank baseline 2026-10-28 (P6)
"""

from __future__ import annotations

import json
import re

import pytest

from app.agents.consulta.v2 import rules as R
from app.agents.consulta.v2 import semcheck as SC
from app.agents.consulta.v2.adapter import EngineDataAccess
from app.agents.consulta.v2.glossary import glossary_answer
from app.agents.consulta.v2.planner import PlanError, validate_plan
from tests.consulta.v2_bank import FIX, ask, ask_case, plan_of


@pytest.mark.parametrize(
    "q",
    [
        "Prepárame los 3 temas para el comité de la semana que viene",
        "dame los tres temas para el comité",
        "¿Qué llevo al comité?",
        "agenda del comité",
    ],
)
def test_committee_agenda_questions(q):
    assert R.is_committee_agenda(q) and R.is_action_question(q)


@pytest.mark.parametrize(
    "q", ["¿Qué debería hacer esta semana?", "temas de conversación", "¿Qué es el comité?"]
)
def test_other_questions_are_not_the_agenda(q):
    assert not R.is_committee_agenda(q)


@pytest.mark.parametrize(
    ("q", "needle"),
    [
        ("¿Qué son las pequeñas cuentas, Sub-CG 0?", "cartera de cuentas pequeñas"),
        ("¿Qué es Sub-CG 0?", "sin cliente asignado"),
        ("¿Qué es Not Assigned?", "sin cliente asignado"),
        ("¿Qué significa Top Client?", "perímetro de la lente Top Clients"),
        ("¿A qué se refiere MM-Cluster?", "Segment = MM-PRD"),
    ],
)
def test_glossary_answers_the_products_own_words(q, needle):
    assert needle in (glossary_answer(q) or "")


@pytest.mark.parametrize(
    "q",
    [
        "¿Cuánto Revenue tienen las pequeñas cuentas?",
        "pequeñas cuentas",
        "¿Qué es una uva?",
    ],
)
def test_glossary_only_answers_definitions_of_its_terms(q):
    assert glossary_answer(q) is None  # GILC / B/(W) go through `definicion`; numbers go through the engine


def test_glossary_has_no_figures():
    from app.agents.consulta.v2.glossary import DEFAULT_GLOSSARY

    names = ("«0»", "Book1", "Q1-Q4", "(D2)", "B2B")  # names of the product, not figures of the close
    # Format examples of the B2B entry (the controller's decision of 2026-11-16, ISSUE-181: B2B is a plain number, «0,45»;
    # test_glossary_h5 requires it): they show HOW a figure is written, they are not figures of the close.
    format_examples = ("(0,45; 1,05)", "(−0,12)")
    ledger_refs = re.compile(r"\(K-\d+\)")  # «(K-054)»: a pointer to the knowledge ledger, not a figure
    for e in DEFAULT_GLOSSARY:
        text = ledger_refs.sub("", str(e["answer"]))
        for n in (*names, *format_examples):
            text = text.replace(n, "")
        assert not any(ch.isdigit() for ch in text), e["term"]


def test_this_month_is_the_loaded_close():
    q = FIX["MM-11"]["question"]
    assert (
        R.current_period_only(q)
        and R.drop_current_period_words(q) == "¿Cuántos clientes de Mid Market tienen Revenue?"
    )
    assert not R.current_period_only("¿Cómo va este mes frente al mes pasado?")
    assert not R.current_period_only("Revenue de octubre")
    assert R.drop_current_period_words("Revenue de octubre") == "Revenue de octubre"


def test_a_sin_fuente_plan_for_this_month_is_sent_back_to_the_planner():
    class _D:
        load_id, period_label = "x", "Sep FY27"

        def period_tokens(self):
            return {"sep", "fy27", "q1"}

    with pytest.raises(PlanError, match="cierre cargado"):
        validate_plan(FIX["MM-11"]["plan"], FIX["MM-11"]["question"], _D())


def test_baseline_mm11_other_period_answer_is_rejected_by_the_verifier():
    reasons = SC.plan_reasons(FIX["MM-11"]["question"], plan_of("MM-11"), False)
    assert any("este mes" in r and "cierre cargado" in r for r in reasons)


# ---------------------------------------------------------------- engine-backed
@pytest.fixture(scope="module")
def access(real_tools):
    return EngineDataAccess(real_tools)


@pytest.mark.data
def test_mt04_committee_topics_are_the_cg_lead_agenda_with_no_llm_call(access, tmp_path):
    res, cli = ask(FIX["MT-04"]["question"], access, tmp_path)
    assert cli.calls == [] and res.verified, res.meta["reasons"]  # neither the planner nor the writer
    from app.lenses import build_page

    agenda = next(s for s in build_page(access.state, "cg-lead", {}).sections if s.id == "agenda").data
    for it in agenda["items"]:  # every topic of the lens, with the lens' own figure
        assert it["gap"]["display"] in res.answer_md and it["scope"] in res.answer_md
    assert "−5.072,19 k$" in res.answer_md and "−5.372,28 k$" in res.answer_md
    assert "SONAE GROUP −706,60 k$" in res.answer_md  # the worst clients of the whole close
    assert "Sin fuente" not in res.answer_md


@pytest.mark.data
def test_a_block_question_with_committee_words_is_the_blocks_actions_not_the_global_agenda(access, tmp_path):
    from app.agents.consulta.v2.followup import resolve_direct

    plan = resolve_direct("Prepárame los temas para el comité de mi cartera NS", {}, access)
    assert plan.intent == "acciones" and plan.topic is None and plan.perimeter.block == "NS"


@pytest.mark.data
def test_ct07_small_accounts_definition_is_the_glossary_not_no_he_entendido(access, tmp_path):
    res, cli = ask(FIX["CT-07"]["question"], access, tmp_path)
    assert cli.calls == [] and res.verified and "cartera de cuentas pequeñas" in res.answer_md
    assert "No he entendido" not in res.answer_md and res.components == []


@pytest.mark.data
def test_no_he_entendido_is_never_verified(access, tmp_path):
    from app.agents.consulta.v2.pipeline import NO_UNDERSTAND

    class _Bad:  # a planner that never produces a valid plan
        plan = {"intent": "no_such_intent"}

    res, _ = ask("blablabla qué sé yo", access, tmp_path, _Bad.plan)
    assert (
        res.answer_md.startswith(NO_UNDERSTAND) and res.verified is False and res.meta["non_answer"] is True
    )


@pytest.mark.data
def test_runner_shows_the_clarification_but_never_as_verified(access, monkeypatch):
    from app.agents.consulta.v2 import pipeline
    from app.consulta import runner

    res = pipeline.AskResult(answer_md=pipeline.NO_UNDERSTAND, verified=False, meta={"non_answer": True})
    monkeypatch.setattr("app.agents.consulta.v2.answer_v2", lambda *a, **k: res)
    out = runner._run_v1_v2("blabla", {}, [], "v2")
    assert out.verified is False and out.answer_md == pipeline.NO_UNDERSTAND


@pytest.mark.data
def test_mm11_this_month_counts_the_clients_with_revenue(access, tmp_path):
    good = {
        "intent": "valor",
        "metrics": ["Revenue"],
        "perimeter": {"filters": {"Segment": "MM-PRD"}},
        "group_by": ["Master Client Level 1 Name"],
    }
    res, _ = ask(FIX["MM-11"]["question"], access, tmp_path, good)
    assert res.verified, res.meta["reasons"]
    assert res.answer_md.startswith("101 de ") and "Sin dato" not in res.answer_md


@pytest.mark.data
def test_mm11_baseline_sin_fuente_plan_is_not_verified(access, tmp_path):
    res, _ = ask_case("MM-11", access, tmp_path)  # a planner that insists on «otros periodos»
    assert res.verified is False and any("este mes" in r for r in res.meta["reasons"])


@pytest.mark.data
def test_ad21_unknown_client_is_not_found_with_close_names(access, tmp_path):
    res, _ = ask_case("AD-21", access, tmp_path)
    assert res.verified and "No encuentro un cliente llamado «ZORGLUB INDUSTRIES»" in res.answer_md
    assert "Sin fuente" not in res.answer_md and "MOHAWK INDUSTRIES" in res.answer_md


@pytest.mark.data
def test_ad21_a_plan_that_filters_a_missing_client_is_also_not_found(access, tmp_path):
    plan = {
        "intent": "valor",
        "metrics": ["Revenue"],
        "perimeter": {"filters": {"Master Client Level 1 Name": "ZORGLUB INDUSTRIES"}},
    }
    res, _ = ask(FIX["AD-21"]["question"], access, tmp_path, plan)
    assert res.verified and "No encuentro un cliente llamado «ZORGLUB INDUSTRIES»" in res.answer_md
    json.dumps(res.meta, default=str)
