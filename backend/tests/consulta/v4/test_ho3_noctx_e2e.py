"""Hold-out NOCTX (promotion v4p): a SELF-CONTAINED «por qué X…» with its own entity and metric was read as a follow-up
(«esta conversación no tiene ninguna»): the regroup shape «por <eje>» swallowed «por qué». Only a question with NO subject of
its own («¿por qué?», «¿y por qué eso?») is a bare follow-up; one that names its subject goes on to the translator, with or
without a focus."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.state.patches import is_bare_follow_up
from tests.consulta.v4.e2e_support import REV_PLAN_ABS, ask, data_access, make_engine, mention, q1, s

BARE = "esta conversación no tiene ninguna"
OK = ("verified", "verified_with_assumption")

OWN_SUBJECT = [
    "¿Por qué LS no llega al plan?",
    "por que I&S tiene tan poco margen",
    "¿Por qué existe Sub-CG '0'?",
    "por qué CLIENT-A se desvía del plan",
    "¿Por qué está en alerta el cluster CL-LS?",
    "por qué LS va peor que el año pasado",
]
NO_SUBJECT = ["por qué?", "¿Por qué?", "¿y por qué?", "¿por qué eso?", "¿por qué el peor?"]


@pytest.mark.parametrize("text", OWN_SUBJECT)
def test_a_why_that_names_its_subject_is_not_a_bare_follow_up(text):
    assert not is_bare_follow_up(text), text


@pytest.mark.parametrize("text", NO_SUBJECT)
def test_a_why_with_no_subject_is_still_a_bare_follow_up(text):
    assert is_bare_follow_up(text), text


@pytest.mark.parametrize("text", ["¿Por qué LS no llega al plan?", "por qué CLIENT-A se desvía del plan"])
def test_a_self_contained_why_reaches_the_translator_without_a_focus(tools, text):
    eng = make_engine(data_access(tools))
    r = ask(eng, text, q1(s("drivers", measures=[REV_PLAN_ABS], perimeter=mention("m2"))))
    assert BARE not in r.answer_md, r.answer_md
    assert len(eng.translator.calls) == 1, (r.meta["outcome"], r.answer_md)
    assert r.meta["outcome"] in OK, r.answer_md


def test_a_self_contained_why_does_not_inherit_the_previous_focus(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "Revenue de CLIENT-A", q1(s(measures=[{"key": "Revenue"}], perimeter=mention("m2"))))
    assert r.meta["outcome"] in OK, r.answer_md
    n = len(eng.translator.calls)
    w = ask(eng, "¿Por qué LS no llega al plan?", q1(s("drivers", measures=[REV_PLAN_ABS], perimeter=mention("m2"))), state=r.meta["state_json"])
    assert len(eng.translator.calls) == n + 1, w.answer_md  # the translator read it: not a patch of the CLIENT-A figure
    assert "LS" in w.answer_md and "CLIENT-A" not in w.answer_md.split("Perímetro")[-1], w.answer_md


def test_a_bare_why_with_no_focus_asks_instead_of_guessing(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "¿por qué?")
    assert r.meta["outcome"] == "clarify" and not eng.translator.calls, r.answer_md


@pytest.mark.parametrize(
    "text", ["¿De dónde salen los números?", "de donde vienen los datos", "¿De dónde salen las cifras?"]
)
def test_where_the_numbers_come_from_with_no_figure_shown_names_the_book(tools, text):
    eng = make_engine(data_access(tools))
    r = ask(eng, text)
    assert BARE not in r.answer_md and "Book1" in r.answer_md and not eng.translator.calls, r.answer_md


def test_where_that_figure_comes_from_with_no_figure_still_asks(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "¿De dónde sale esa cifra?")
    assert BARE in r.answer_md, r.answer_md


@pytest.mark.parametrize("text", ["¿Qué periodo tengo cargado?", "qué mes tengo cargado", "¿Qué periodo hay cargado ahora?"])
def test_the_loaded_period_is_answered_not_a_menu(tools, text):
    eng = make_engine(data_access(tools))
    r = ask(eng, text)
    assert r.meta["outcome"] in OK and "¿Qué quieres ver?" not in r.answer_md and not eng.translator.calls, r.answer_md
