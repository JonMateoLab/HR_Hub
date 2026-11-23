"""ISSUE-081 on the real close (`-m data`): the plans the synthetic user's turns produced (a level-led `comparar`, or one led by
attainment) decide «¿quién cumple mejor?» by the % against the plan: MedTech (above plan) beats Pharma (far below)."""

from __future__ import annotations

import pytest

from tests.consulta.v4.e2e_support import VS, ask, data_access, make_engine, mention, q1, s

pytestmark = pytest.mark.data
OK = ("verified", "verified_with_assumption")
Q = "¿MedTech o Pharma, quién cumple mejor en Sales?"
SALES = {"key": "Sales"}


def _plan(measures):
    return q1(s("comparar", measures=measures, sides={"perimeters": [mention("m1"), mention("m2")], "winner": "max"}))


@pytest.mark.parametrize("measures", [
    [SALES, {"key": "Sales", "vs": VS("plan", "attainment")}],  # the shape of P3 conv1 t9
    [SALES, {"key": "Sales", "vs": VS("plan", "abs")}, {"key": "Sales", "vs": VS("plan", "pct")}],  # the clicked option
    [SALES],
])
def test_medtech_beats_pharma_by_the_pct_against_the_plan(real_tools, measures):
    eng = make_engine(data_access(real_tools))
    r = ask(eng, Q, _plan(measures))
    assert r.meta["outcome"] in OK, r.answer_md
    assert "Va mejor" in r.answer_md and "MedTech" in r.answer_md.split("Va mejor", 1)[1][:60], r.answer_md
    assert len(eng.translator.calls) == 1, "answered at once"
