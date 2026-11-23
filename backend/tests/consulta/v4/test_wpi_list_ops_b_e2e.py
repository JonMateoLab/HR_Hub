"""Trait 1b end to end on the synthetic close: the list-op gaps (a drill into one row of the list, a list of blocks, a sum of
a sign subset, a list-op after a clarify turn). After the first turn nothing calls the translator unless a test says so.

Synthetic close: Life Sciences has two clients, both 100 k$ under plan (-20 %); two blocks are listed (JC above plan, NS
below), so every sign and sum is hand-checkable."""

from __future__ import annotations

import pytest

from tests.consulta.v4.e2e_support import (
    REV,
    REV_PLAN_ABS,
    REV_PLAN_PCT,
    ask,
    data_access,
    make_engine,
    mention,
    q1,
    s,
)

OK = ("verified", "verified_with_assumption")


def follow(eng, prev, text, plan=None):
    calls = len(eng.translator.calls)
    r = ask(eng, text, plan, state=prev.meta["state_json"])
    return r, len(eng.translator.calls) - calls


def recognised(eng, prev, text):
    r, llm = follow(eng, prev, text)
    bad = {k: v for k, v in r.meta["verifier"]["checks"].items() if v == "fail"}
    assert r.meta["path"] == "recognizer" and llm == 0, (r.meta["path"], llm)
    assert r.meta["outcome"] in OK and not bad, (r.answer_md, bad)
    return r


@pytest.fixture()
def clients(tools):
    eng = make_engine(data_access(tools))
    r1 = ask(
        eng,
        "Revenue de Life Sciences frente al plan",
        q1(s(measures=[REV, REV_PLAN_ABS], perimeter=mention("m2"))),
    )
    return eng, recognised(eng, r1, "¿y por cliente?")


@pytest.fixture()
def blocks(tools):
    eng = make_engine(data_access(tools))
    r1 = ask(
        eng,
        "Los bloques vs plan en % de revenue, de mejor a peor",
        q1(s("ranking", measures=[REV_PLAN_PCT], group_by=[{"kind": "set", "name": "responsable_block"}],
             order={"by": REV_PLAN_PCT, "dir": "desc"})),
    )  # fmt: skip
    assert r1.meta["outcome"] in OK
    return eng, r1


# ---------------------------------------------------------------- K26: the negatives, how many, how much deviation
def test_k26_negatives_then_how_many_then_how_much_deviation_all_on_the_rows_shown(clients):
    eng, r = clients
    r = recognised(eng, r, "Quédate solo con los negativos.")
    r = recognised(eng, r, "¿Cuántos son?")
    assert "2 de 2" in r.answer_md
    r = recognised(eng, r, "¿Cuánto suman de desviación?")
    assert "800,00 k$ frente a plan 1.000,00 k$ (−200,00 k$" in r.answer_md  # the deviation column, not the 800 k$ of revenue alone
    assert "CLIENT-A" in r.answer_md and "CLIENT-B" in r.answer_md


# ---------------------------------------------------------------- K28: a list of blocks and a drill into its last row
def test_k28_the_last_block_in_k_dollars_then_the_count_and_the_sum_of_the_negatives_of_the_whole_list(
    blocks,
):
    eng, r = blocks
    r = recognised(eng, r, "El último, ¿cuánto es en k$?")
    assert (
        "NS" in r.answer_md and "−200,00 k$" in r.answer_md and "(abs)" in r.answer_md
    )  # same measure, absolute form
    r = recognised(eng, r, "¿Cuántos están en positivo?")
    assert (
        "1 de 2 bloques" in r.answer_md and "JC" in r.answer_md
    )  # the list of blocks, not the one just opened
    r = recognised(eng, r, "¿Y cuánto suman los negativos?")
    assert "−200,00 k$" in r.answer_md  # NS alone is under plan; JC is above it and stays out


def test_a_block_list_is_cut_by_its_displayed_order(blocks):
    eng, r = blocks
    r = recognised(eng, r, "quita el último")
    assert "JC" in r.answer_md.split("Perímetro")[0]


# ---------------------------------------------------------------- K61: a list-op right after a clarify turn
def test_k61_the_one_with_most_after_a_clarify_turn_is_not_taken_from_a_list_that_was_never_shown(tools):
    eng = make_engine(data_access(tools))
    r1 = ask(eng, "Missing rev de LS", q1(s(measures=[{"key": "Missing Revenues"}], perimeter=mention("m2"))))
    calls = len(eng.translator.calls)
    r2 = ask(eng, "¿Y el mejor?", state=r1.meta["state_json"])  # trait 5: the code asks (no translator, no figure)
    assert r2.meta["outcome"] == "clarify" and r2.meta["state_json"]["pending"] is not None
    assert r2.meta["path"] == "recognizer" and len(eng.translator.calls) == calls
    # one figure was shown and then a question: there are no rows to take the top of; the user's pick runs the option
    r3 = ask(eng, "El que más tiene.", state=r2.meta["state_json"])
    assert r3.meta["path"] == "pending" and r3.meta["outcome"] in OK and len(eng.translator.calls) == calls
