"""Golden G08 (ISSUE-162, translator class): «¿Qué diferencia hay entre B/(W) Plan y B/(W) Plan Operations en Revenue?» came back from the
translator as a `definicion` that also carried the two Revenue measures against plan: the engine answered the glossary text, VERIFIED, with
neither figure (the golden turn went from unverified to WRONG-VERIFIED). A definition is words; a step that asks for figures is a data
question. QV-21 rejects a `definicion` that carries measures (the translator re-writes it once), so no answer can drop the figures the plan
named. Synthetic close; the phrasings are the family of the question, not its text."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.qpl import load_catalog, parse_turn_plan, validate
from tests.consulta.v4.e2e_support import REV, VS, ask, data_access, make_engine, q1, s

CAT = load_catalog()
OK = ("verified", "verified_with_assumption")
STD = {"key": "Revenue", "vs": VS("plan", "abs")}
OPS = {"key": "Revenue", "variant": "operations", "vs": VS("plan", "abs")}


def _codes(measures, term):
    plan = parse_turn_plan({"type": "query", "steps": [{"id": "s1", "output": "definicion", "measures": measures, "definition": {"term": term}}]})
    return {e.code for e in validate(plan, CAT)}


@pytest.mark.parametrize("term", ["B2B", "Not Assigned", "Sub-CG"])
@pytest.mark.parametrize("measures", [[STD, OPS], [REV], [STD]])
def test_a_definition_that_carries_measures_is_rejected(measures, term):
    assert "QV-21" in _codes(measures, term)


@pytest.mark.parametrize("term", ["B2B", "Not Assigned", "Sub-CG"])
def test_a_plain_definition_has_no_measures_and_passes(term):
    assert "QV-21" not in _codes([], term)


def test_the_data_question_with_the_same_measures_is_answered_with_both_figures(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "¿Qué diferencia hay entre B/(W) Plan y B/(W) Plan Operations en Revenue?", q1(s(measures=[STD, OPS])))
    assert r.meta["outcome"] in OK and "−392,00 k$" in r.answer_md, r.answer_md
