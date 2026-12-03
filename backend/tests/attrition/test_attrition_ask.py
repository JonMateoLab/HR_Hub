"""Attrition Ask on the synthetic export: the pieces of a question, the refusals, and the same question in three languages."""

from __future__ import annotations

import pytest

from app.attrition import ask


def _md(eng, q):
    return ask.answer(q, eng)["answer_md"]


def test_the_default_is_total_attrition_over_twelve_months(eng):
    a = ask.answer("How is attrition doing?", eng)
    assert "13,2 %" in a["answer_md"] and a["verified"]  # 108 / 820
    assert any("12 months" in x for x in a["assumptions"])


def test_voluntary_and_involuntary_are_told_apart(eng):
    assert "11,6 %" in _md(eng, "voluntary attrition")  # 95 / 820
    assert "1,6 %" in _md(eng, "involuntary attrition")  # 13 / 820
    assert "1,6 %" in _md(eng, "Tasa de bajas involuntarias")  # «involuntarias» is not «voluntarias»


def test_how_many_asks_the_separations_not_the_rate(eng):
    assert "**9** total separations" in _md(eng, "How many people left in Portugal?")


def test_highest_unit_defaults_to_the_units_of_spp_and_small_ones_are_not_compared(eng):
    a = ask.answer("Which unit has the highest attrition?", eng)
    assert (
        "**Beta**" in a["answer_md"]
        and "22,0 %" in a["answer_md"]
        and any("Units of SPP" in x for x in a["assumptions"])
    )
    md = _md(eng, "Which country has the highest attrition?")
    assert "**Spain**" in md or "**Portugal**" in md


def test_by_level_and_by_unit_tables(eng):
    a = ask.answer("Attrition by level", eng)
    assert [r["label"] for r in a["components"][0]["rows"]] == ["Analyst", "Manager"] and a["components"][0][
        "columns"
    ][0] == "Headcount"
    a = ask.answer("Voluntary attrition by unit", eng)
    labels = [r["label"] for r in a["components"][0]["rows"]]
    assert "Alpha" in labels and "Commercial" not in labels


def test_a_unit_a_country_and_a_level_cross(eng):
    a = ask.answer("Attrition of Analysts in Alpha", eng)
    assert (
        "SPP › Alpha · Analyst" in a["answer_md"]
        and a["verified"]
        and any("estimates" in x for x in a["assumptions"])
    )
    assert "SPP › Alpha · Portugal" in _md(eng, "attrition of Alpha in Portugal")


def test_a_name_that_exists_under_two_parents_is_taken_as_the_one_of_spp_and_said_so(eng):
    a = ask.answer("What is the attrition of Alpha?", eng)
    assert "SPP › Alpha" in a["answer_md"] and any(
        "Technology › Alpha" not in x and "taken as SPP › Alpha" in x for x in a["assumptions"]
    )


def test_compare_two_units(eng):
    a = ask.answer("Alpha vs Beta", eng)
    assert (
        a["verified"]
        and "**SPP › Beta** 22,0 %" in a["answer_md"]
        and "**SPP › Alpha** 12,4 %" in a["answer_md"]
    )


def test_headcount_and_growth(eng):
    md = _md(eng, "What is the headcount and its growth?")
    assert "**806**" in md and "820" in md


def test_evolution_is_refused_because_there_is_no_history(eng):
    a = ask.answer("How has attrition evolved by month?", eng)
    assert a["outcome"] == "clarify" and "no history" in a["answer_md"]


def test_a_hidden_unit_is_refused_and_not_listed(eng):
    a = ask.answer("What is the attrition of Commercial?", eng)
    assert a["outcome"] == "clarify" and "not shown" in a["answer_md"]
    assert "Commercial" not in ask.answer("Voluntary attrition by unit", eng)["answer_md"]


def test_an_unknown_name_is_refused_never_ignored(eng):
    a = ask.answer("What is the attrition of Keepler?", eng)
    assert a["outcome"] == "clarify" and "Keepler" in a["answer_md"] and "Alpha" in a["answer_md"]
    assert "Commercial" not in a["answer_md"]  # the list of units never names a hidden one


def test_a_question_it_does_not_understand(eng):
    a = ask.answer("what is the weather", eng)
    assert a["outcome"] == "clarify" and "did not understand" in a["answer_md"]


@pytest.mark.parametrize(
    "q",
    [
        "Which unit has the highest attrition?",
        "¿Qué unidad tiene la mayor rotación?",
        "Qual unidade tem a maior rotacao?",
    ],
)
def test_the_same_question_in_three_languages(eng, q):
    assert "**Beta**" in _md(eng, q)
