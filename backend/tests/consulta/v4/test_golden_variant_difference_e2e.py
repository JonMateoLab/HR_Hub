"""Golden G08 (root cause): «¿Qué diferencia hay entre B/(W) Plan y B/(W) Plan Operations en Revenue?» was answered as a definition
of «Revenue» next to the variant text (the relation recogniser took «Revenue» for the second term, VC-03 failed and the turn ended
unverified, with no figure). «en Revenue» is the SCOPE of the difference: it is a data question (the two variants of that
measure side by side), for the translator. A difference between two plain terms stays a definition."""

from __future__ import annotations

import pytest

from tests.consulta.v4.e2e_support import VS, ask, data_access, make_engine, q1, s

OK = ("verified", "verified_with_assumption")
STD = {"key": "Revenue", "vs": VS("plan", "abs")}
OPS = {"key": "Revenue", "variant": "operations", "vs": VS("plan", "abs")}


@pytest.mark.parametrize(
    "text",
    [
        "¿Qué diferencia hay entre B/(W) Plan y B/(W) Plan Operations en Revenue?",
        "¿Qué diferencia hay entre B/(W) Plan y B/(W) Plan Operations para Revenue?",
        "diferencia entre el B/(W) Plan y el B/(W) Plan Operations de Revenue",
    ],
)
def test_a_difference_scoped_to_a_metric_is_the_two_variants_of_it(tools, text):
    eng = make_engine(data_access(tools))
    r = ask(eng, text, q1(s(measures=[STD, OPS])))
    assert eng.translator.calls, "it went to the translator: a data question"
    assert r.meta["outcome"] in OK, r.answer_md
    assert "−392,00 k$" in r.answer_md and "(Operations)" in r.answer_md, r.answer_md


@pytest.mark.parametrize(
    "text",
    [
        "¿Qué diferencia hay entre Sales y Revenue?",
        "¿Qué diferencia hay entre B/(W) Plan y B/(W) Plan Operations?",
    ],
)
def test_a_difference_between_two_terms_stays_a_definition(tools, text):
    eng = make_engine(data_access(tools))
    r = ask(eng, text)
    assert not eng.translator.calls, r.answer_md
    assert r.meta["path"] == "recognizer", r.meta
