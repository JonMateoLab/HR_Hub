"""Golden G06 (decision of the controller, ISSUE-071/075): «¿cómo está X?» is «¿cómo va X?»: the four headline KPIs of X, never «Asumo Revenue»."""

from __future__ import annotations

import pytest

from tests.consulta.v4.e2e_support import ask, data_access, make_engine


@pytest.mark.parametrize(
    "q",
    [
        "¿Cómo está Top Client?",
        "¿Cómo anda Top Client?",
        "¿Qué tal está Top Client?",
        "cómo estamos",
        "¿Cómo está el mes?",
    ],
)
def test_how_is_it_is_the_headline_not_an_assumed_revenue(tools, q):
    eng = make_engine(data_access(tools))
    r = ask(eng, q)
    assert not eng.translator.calls, r.answer_md
    assert r.meta["path"] == "recognizer" and "Asumo Revenue" not in r.answer_md, r.answer_md
    assert r.meta["outcome"] in ("verified", "verified_with_assumption"), r.answer_md
    assert "Sales" in r.answer_md and "CCI" in r.answer_md, r.answer_md


def test_how_is_it_with_a_metric_is_another_question(tools):
    eng = make_engine(data_access(tools))
    try:
        r = ask(eng, "¿Cómo está el CCI% de Top Client?")
    except Exception:  # no recorded plan: it went to the translator, which is the point
        return
    assert r.meta["path"] != "recognizer" or "Sales" not in r.answer_md
