"""Decisión del controller 2026-11-04 (synthetic users P1, C): «¿cómo vamos?» with no metric named answers the four headline KPIs of
the perimeter in one block (Revenue, Sales, CCI%, Missing Rev), each with its deviation frente a plan and its severity from the
alert rules the lenses use. Engine figures only, no LLM, never «Asumo Revenue», and the same figures as the lens page."""

from __future__ import annotations

import pytest

from app.lenses import build_page
from app.lenses.common import v
from tests.consulta.v4.e2e_support import ask, data_access, make_engine

OK = ("verified", "verified_with_assumption")
CUES = ["¿cómo vamos?", "¿cómo vamos este mes?", "¿qué tal el mes?", "resumen", "dame un resumen del cierre",
        "¿cómo va SPP?"]


def _cards(state):
    return {c.kpi: c for c in build_page(state, "cg-lead", {}).cards}


@pytest.mark.parametrize("q", CUES)
def test_how_are_we_doing_gives_the_four_kpis_without_assuming_revenue(tools, q):
    eng = make_engine(data_access(tools))
    r = ask(eng, q)
    assert r.meta["outcome"] in OK and r.meta["path"] == "recognizer" and not eng.translator.calls, r.answer_md
    assert "Asumo" not in r.answer_md, r.answer_md
    for kpi in ("Revenue:", "Sales:", "CCI%:", "Missing Rev:"):
        assert kpi in r.answer_md, (kpi, r.answer_md)
    assert r.answer_md.count("frente a plan") >= 3  # Revenue, Sales, CCI% (Missing Rev has no plan)


def test_how_is_my_perimeter_doing_asks_the_block_without_one_and_answers_it_with_one(tools):
    """«mi perímetro» follows the ISSUE-065 decision: no block on the profile -> «¿De qué bloque?»; one block -> its KPIs."""
    eng = make_engine(data_access(tools))
    asked = ask(eng, "¿cómo va mi perímetro?")
    assert asked.meta["outcome"] == "clarify" and "¿De qué bloque?" in asked.answer_md, asked.answer_md
    r = ask(eng, "¿cómo va mi perímetro?", _user_blocks=["NS"])
    assert r.meta["outcome"] in OK and "NS" in r.answer_md and "Asumo" not in r.answer_md, r.answer_md
    for kpi in ("Revenue:", "Sales:", "CCI%:", "Missing Rev:"):
        assert kpi in r.answer_md, (kpi, r.answer_md)


def test_the_figures_and_severities_are_the_lens_page_s(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "¿cómo vamos?")
    cards = _cards(eng.data.state)
    lines = {ln.split(":")[0].lstrip("- "): ln for ln in r.answer_md.splitlines() if ":" in ln}
    for kpi, c in cards.items():
        ln = lines[kpi]
        assert v(c.value, c.unit)["display"] in ln, (kpi, ln)
        assert c.severity in ln, (kpi, c.severity, ln)  # the label of the alert rules, same function as the lens
        if c.vs_plan is not None and c.vs_plan.abs is not None:
            assert v(c.vs_plan.abs, c.vs_plan.unit or "k$")["display"] in ln, (kpi, ln)
        if c.vs_plan is not None and c.vs_plan.pct is not None:
            assert v(c.vs_plan.pct, "ratio")["display"] in ln, (kpi, ln)


def test_a_named_metric_is_not_a_headline(tools):
    from tests.consulta.v4.e2e_support import REV, q1, s

    eng = make_engine(data_access(tools))
    r = ask(eng, "¿cómo va el Revenue?", q1(s(measures=[REV])))
    assert "Sales:" not in r.answer_md and "Missing Rev:" not in r.answer_md


def test_the_headline_is_a_meta_aside_the_next_question_can_build_on(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "¿cómo vamos?")
    assert r.meta["state_json"]["meta_focus"]["query"]["steps"][0]["meta"]["source"] == "headline"
