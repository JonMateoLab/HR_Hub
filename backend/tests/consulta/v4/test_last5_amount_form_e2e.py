"""Qset2 C21#1 (v4j-nightly): «¿y en k$?» after a list by % is the amount of the same deviation. The translator wrote a patch that changed nothing in v4j and
the verified answer ignored the request; the follow-up recogniser now reads the amount form. SYNTHETIC close."""

from __future__ import annotations

import pytest

from tests.consulta.v4.e2e_support import REV_PLAN_PCT, VS, ask, data_access, make_engine, q1, s

OK = ("verified", "verified_with_assumption")
SUBCG = [{"kind": "dim", "name": "Sub-CG"}]


def _pct_list(eng, tools):
    order = {"by": REV_PLAN_PCT, "dir": "desc"}
    return ask(
        eng,
        "¿Qué Sub-CG mejora más respecto a su plan en %?",
        q1(s("ranking", measures=[REV_PLAN_PCT], group_by=SUBCG, order=order)),
    )


@pytest.mark.parametrize("q", ["¿y en k$?", "y en importes", "¿Y en valor absoluto?", "y en cantidades"])
def test_the_amount_follow_up_after_a_percentage_list_shows_the_amounts(tools, q):
    eng = make_engine(data_access(tools))
    first = _pct_list(eng, tools)
    assert first.meta["outcome"] in OK, first.answer_md
    n = len(eng.translator.calls)
    r = ask(eng, q, state=first.meta["state_json"])
    assert len(eng.translator.calls) == n, r.answer_md  # a recogniser, not the translator
    assert r.meta["outcome"] in OK, r.answer_md
    assert "k$" in r.answer_md.split("```")[0] and VS("plan", "abs")["form"] == "abs", r.answer_md
    assert "(abs)" in r.answer_md or "k$ frente" in r.answer_md or "(+" in r.answer_md, r.answer_md


def test_a_percentage_follow_up_after_an_amount_list_is_unchanged(tools):
    eng = make_engine(data_access(tools))
    first = ask(
        eng,
        "Sub-CG por Revenue vs plan",
        q1(s("ranking", measures=[{"key": "Revenue", "vs": VS("plan", "abs")}], group_by=SUBCG)),
    )
    r = ask(eng, "¿y en %?", state=first.meta["state_json"])
    assert "%" in r.answer_md
