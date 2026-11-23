"""Golden G31 (root cause): «¿y el año pasado?» right after a figure is the comparison against last year (the k€ basis), not
another period. «año pasado» reads two ways on its own (the comparison, or a period the close does not hold); with a figure on
screen and nothing else in the question, the comparison is the one the user means. The first turn of a conversation, and a
question that names anything else, keep the honest «sin fuente»."""

from __future__ import annotations

import pytest

from tests.consulta.v4.e2e_support import REV, ask, data_access, make_engine, mention, q1, s

OK = ("verified", "verified_with_assumption")


def _first(eng):
    return ask(eng, "Revenue de LS", q1(s(measures=[REV], perimeter=mention("m2"))))


@pytest.mark.parametrize("text", ["¿y el año pasado?", "¿Y el año anterior?", "y año pasado"])
def test_the_last_year_after_a_figure_is_the_comparison(tools, text):
    eng = make_engine(data_access(tools))
    r = _first(eng)
    n = len(eng.translator.calls)
    r = ask(eng, text, state=r.meta["state_json"])
    assert len(eng.translator.calls) == n, r.answer_md
    assert r.meta["outcome"] in OK, r.answer_md
    assert "k€" in r.answer_md and "sin dato" not in r.answer_md.lower(), r.answer_md


def test_without_a_figure_the_phrase_is_not_read_as_a_comparison(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "¿y el año pasado?")
    assert r.meta["outcome"] != "verified", (
        r.answer_md
    )  # nothing to compare: it asks, it never answers a figure


def test_a_question_with_more_than_the_phrase_keeps_both_readings(tools):
    eng = make_engine(data_access(tools))
    r = _first(eng)
    r = ask(eng, "¿Cómo fue el mejor cliente el año pasado?", state=r.meta["state_json"])
    assert r.meta["outcome"] != "verified" or "k€" not in r.answer_md, r.answer_md


def test_another_period_after_a_figure_is_still_a_no(tools):
    eng = make_engine(data_access(tools))
    r = _first(eng)
    r = ask(eng, "¿y en octubre?", state=r.meta["state_json"])
    assert r.meta["outcome"] == "honest_no", r.answer_md
