"""Trait 1 end to end on the synthetic close: the list operations go recogniser -> state -> compile -> execute -> VC verifier
-> answer with NO model call, over the rows the first answer SHOWED. Every figure is the engine's.

Synthetic close, Life Sciences: two clients, both under plan by 100 k$ (-20 %), so every sign / sum is hand-checkable."""

from __future__ import annotations

import pytest

from tests.consulta.v4.e2e_support import REV, REV_PLAN_ABS, ask, data_access, make_engine, mention, q1, s

OK = ("verified", "verified_with_assumption")


@pytest.fixture()
def listed(tools):
    eng = make_engine(data_access(tools))
    r1 = ask(
        eng,
        "Revenue de Life Sciences frente al plan",
        q1(s(measures=[REV, REV_PLAN_ABS], perimeter=mention("m2"))),
    )
    r2 = ask(eng, "¿y por cliente?", state=r1.meta["state_json"])
    assert r2.meta["path"] == "recognizer" and r2.meta["outcome"] in OK, r2.answer_md
    assert [r[0] for r in r2.meta["state_json"]["results"][-1]["rows"]] == ["CLIENT-A", "CLIENT-B"]
    return eng, r2


def follow(listed, text):
    eng, prev = listed
    calls = len(eng.translator.calls)
    r = ask(eng, text, state=prev.meta["state_json"])
    assert len(eng.translator.calls) == calls, "no LLM call: the recogniser answered"
    assert r.meta["path"] == "recognizer"
    bad = {k: v for k, v in r.meta["verifier"]["checks"].items() if v == "fail"}
    assert r.meta["outcome"] in OK and not bad, (r.answer_md, bad)
    return r


@pytest.mark.parametrize("text", ["¿cuánto suman estos?", "¿Cuánto suman los 2?", "¿cuánto suman?"])
def test_sum_of_the_shown_rows_is_the_engines_figure_over_exactly_those_rows(listed, text):
    r = follow(listed, text)
    assert "−200,00 k$" in r.answer_md and "CLIENT-A" in r.answer_md and "CLIENT-B" in r.answer_md


def test_count_of_negatives_among_the_rows_shown(listed):
    r = follow(listed, "¿cuántos están en negativo?")
    assert "2 de 2" in r.answer_md


def test_count_of_positives_when_none_is_an_honest_zero_not_a_failure(listed):
    r = follow(listed, "¿cuántos están en positivo?")
    assert "0 de 2" in r.answer_md


def test_k26_1_keep_only_the_negatives_of_the_list_shown(listed):
    r = follow(listed, "Quédate solo con los negativos.")
    assert "CLIENT-A" in r.answer_md and "CLIENT-B" in r.answer_md


def test_dropping_the_last_row_keeps_the_ones_shown_before_it(listed):
    r = follow(listed, "quita el último")
    assert "CLIENT-A" in r.answer_md and "CLIENT-B" not in r.answer_md.split("Perímetro")[0]


def test_the_one_with_most_is_the_top_row_of_the_list_shown(listed):
    r = follow(listed, "el que más tiene")
    assert "CLIENT-" in r.answer_md and r.meta["assumptions"]  # says which measure it took
