"""Ask of Supply & Demand: what it understands, what it refuses, and that the figures are the engine's."""

from __future__ import annotations

import pytest

from app.supply import ask


@pytest.fixture(autouse=True)
def demand_on(monkeypatch):
    """The Demand answers exist in the engine; the portal switches them off until the Demand sheet is built."""
    monkeypatch.setattr(ask, "DEMAND_IN_ASK", True)


def reply(eng, q):
    return ask.answer(q, eng)


def test_while_demand_has_no_sheet_ask_answers_supply_only(eng, monkeypatch):
    monkeypatch.setattr(ask, "DEMAND_IN_ASK", False)
    refused = ask.answer("Which unit has the most overdue roles?", eng)
    assert refused["outcome"] == "unsupported" and "not available" in refused["answer_md"]
    both = ask.answer("How are we doing?", eng)
    assert both["outcome"] == "verified" and [c["id"] for c in both["components"]] == ["supply"] and "open roles" not in both["answer_md"]
    assert "Demand" not in ask.answer("hello there", eng)["answer_md"]


def test_staffable_now(eng):
    a = reply(eng, "How many people are staffable now?")
    assert a["outcome"] == "verified" and "23 people are now staffable out of 148" in a["answer_md"]


def test_lta_in_a_unit(eng):
    assert "5 people are LTA" in reply(eng, "How many LTA in Alpha?")["answer_md"]


def test_open_demand_and_sold(eng):
    assert "27 of the 36 open roles are sold" in reply(eng, "How much open demand do we have and how much is sold?")["answer_md"]


def test_overdue_says_where_it_stands_against_the_target(eng):
    a = reply(eng, "How many roles are overdue in Alpha?")["answer_md"]
    assert "4 of the 20 open roles are overdue" in a and "alert" in a


def test_the_same_question_in_three_languages(eng):
    qs = ["How many people are staffable now in Spain?", "¿Cuántas personas están staffable ahora en España?", "Quantas pessoas estão staffable agora em Spain?"]
    assert len({reply(eng, x)["answer_md"] for x in qs}) == 1


def test_a_cut_by_level_and_a_ranking(eng):
    a = reply(eng, "Staffable people by level")
    assert a["components"][0]["rows_total"] >= 3
    assert "Alpha" in reply(eng, "Which unit has the most overdue roles?")["answer_md"]


def test_clients_and_status(eng):
    assert "BBVA" in reply(eng, "Who are the top clients by open demand?")["answer_md"]
    assert reply(eng, "open demand by role status")["components"][0]["id"] == "statuses"


def test_month_by_month_flags_the_approximate_history(eng):
    a = reply(eng, "How has open demand evolved month by month?")
    assert "approx" in a["answer_md"] and a["components"][0]["rows"][0]["label"].endswith("(approx.)")


def test_a_name_that_is_not_in_the_data_is_refused_not_ignored(eng):
    a = reply(eng, "Open demand in Keepler")
    assert a["outcome"] == "unsupported" and "Keepler" in a["answer_md"]


def test_hidden_units_are_refused(eng):
    assert "not shown" in reply(eng, "Open demand in Commercial")["answer_md"]


def test_a_month_without_a_file_is_refused_with_the_months_there_are(eng):
    a = reply(eng, "How many people were staffable in March?")
    assert a["outcome"] == "unsupported" and "Sep 2026" in a["answer_md"] and "Oct 2026" in a["answer_md"]


def test_a_named_month_picks_that_file(eng):
    assert "0 people" in reply(eng, "How many people were staffable in September?")["answer_md"]


def test_comparison(eng):
    a = reply(eng, "compare Alpha and Beta")
    assert [c["id"] for c in a["components"]] == ["supply-compare", "demand-compare"]


def test_gibberish_gets_suggestions(eng):
    a = reply(eng, "hello there")
    assert a["outcome"] == "unsupported" and a["next_steps"]


@pytest.mark.parametrize("q", ["How are we doing?", "supply and demand", "Why is overdue so high in Alpha?"])
def test_overview_questions_answer(eng, q):
    assert reply(eng, q)["outcome"] == "verified"
