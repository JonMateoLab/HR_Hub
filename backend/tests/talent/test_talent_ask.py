"""Ask of Talent Acquisition: what it understands, what it refuses, and that the figures are the engine's."""

from __future__ import annotations

import pytest

from app.talent import ask


def reply(eng, q):
    return ask.answer(q, eng)


def test_open_positions(eng):
    a = reply(eng, "How many positions are open?")
    assert a["outcome"] == "verified" and "25 open positions (15 requisitions)" in a["answer_md"] and "10 are past their start date" in a["answer_md"]


def test_overdue_in_a_unit(eng):
    assert "Alpha: 10 overdue open positions" in reply(eng, "How many open positions are overdue in Alpha?")["answer_md"]


def test_the_same_question_in_three_languages(eng):
    qs = ["How many open positions are there in Portugal?", "¿Cuántas posiciones abiertas hay en Portugal?", "Quantas vagas abertas há em Portugal?"]
    assert len({reply(eng, x)["answer_md"] for x in qs}) == 1


def test_ranking_by_unit_says_the_hidden_ones_are_inside_the_total(eng):
    a = reply(eng, "Which unit has the most open positions?")["answer_md"]
    assert "Alpha" in a and "does not show" in a or "do not show" in a


def test_joiners_by_source(eng):
    a = reply(eng, "How many joiners do we have and where do they come from?")["answer_md"]
    assert "Job Boards with 8" in a


def test_offer_rejection_reasons(eng):
    assert "Economic reasons with 3" in reply(eng, "Why are offers rejected?")["answer_md"]


def test_when_the_filled_positions_start(eng):
    a = reply(eng, "When will the filled positions start?")
    assert a["components"][0]["id"] == "filled-by-month" and "committed accepts still to start" in a["answer_md"]


def test_a_level_in_the_question_filters_the_candidates(eng):
    a = reply(eng, "How many managers are in process?")["answer_md"]
    assert "Manager" in a and "candidates in process" in a


def test_overview_and_ageing(eng):
    assert reply(eng, "How are we doing?")["outcome"] == "verified"
    assert "more than 90 days old" in reply(eng, "How old are the open requisitions?")["answer_md"]


def test_evolution_by_monthly_file(two_months):
    a = reply(two_months, "How has it evolved month by month?")
    assert "from 7 in Sep 2026 to 25 in Oct 2026" in a["answer_md"]


def test_a_name_that_is_not_in_the_data_is_refused_not_ignored(eng):
    a = reply(eng, "Open positions in Keepler")
    assert a["outcome"] == "unsupported" and "Keepler" in a["answer_md"]


def test_hidden_units_are_refused(eng):
    assert "not shown" in reply(eng, "Open positions in Commercial")["answer_md"]


def test_a_month_without_a_file_is_refused_with_the_months_there_are(eng):
    a = reply(eng, "How many joiners in March?")
    assert a["outcome"] == "unsupported" and "Oct 2026" in a["answer_md"]


def test_comparison(eng):
    a = reply(eng, "compare Alpha and Beta")
    assert [c["id"] for c in a["components"]] == ["compare-pos", "compare-cand"]


def test_gibberish_gets_suggestions(eng):
    a = reply(eng, "hello there")
    assert a["outcome"] == "unsupported" and a["next_steps"]


@pytest.mark.parametrize("q", ["Open positions by skill", "Candidates by Org Unit L3", "Open positions by city", "Which skill has the lowest share filled?"])
def test_cuts_answer(eng, q):
    assert reply(eng, q)["outcome"] == "verified"


def test_org_unit_l2_in_the_question(eng):
    a = reply(eng, "How many positions are open in Technology?")["answer_md"]
    assert a.startswith("Technology: 6 open positions")
    assert reply(eng, "How many positions are open?")["answer_md"].startswith("SPP Iberia: 25 open")  # «SPP Iberia» is not a filter
