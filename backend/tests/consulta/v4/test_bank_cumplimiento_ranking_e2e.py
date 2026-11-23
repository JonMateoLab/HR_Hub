"""Bank MM-06 (ISSUE-159): «cumplimiento del plan por <eje>» is the list of the groups by their % against the plan, worst first. The
translator led with the LEVEL (Revenue) and left the order out, so the groups came by size under «N X con mayor Revenue». The ONE place of
the rule is `qpl/winner.py::lead_by_variation` (it already did it for a `comparar` that names a winner); VC-03 is the net."""

from __future__ import annotations

import pytest

from tests.consulta.v4.e2e_support import VS, ask, data_access, make_engine, q1, s

OK = ("verified", "verified_with_assumption")
ATT = {"key": "Revenue", "vs": VS("plan", "attainment")}
BY_SUBCG = [{"kind": "dim", "name": "Sub-CG"}]


@pytest.mark.parametrize(
    "text",
    ["Cumplimiento del plan por Sub-CG", "¿Cuál es el cumplimiento del plan por Sub-CG?", "cumplimiento por Sub-CG"],
)
def test_a_cumplimiento_list_is_ordered_by_the_percentage_worst_first(tools, text):
    eng = make_engine(data_access(tools))
    r = ask(eng, text, q1(s("ranking", measures=[{"key": "Revenue"}, ATT], group_by=BY_SUBCG)))
    assert r.meta["outcome"] in OK, r.answer_md
    assert "mayor Revenue" not in r.answer_md, r.answer_md
    first = r.answer_md.index("LS")  # attainment 80 % is the worst of the close, Top Client / I&S are 111 %
    assert first < r.answer_md.index("Top Client"), r.answer_md
    assert "80,00 %" in r.answer_md, r.answer_md


def test_a_list_by_size_that_does_not_ask_cumplimiento_keeps_its_order(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "Revenue por Sub-CG y su cumplimiento", q1(s("ranking", measures=[{"key": "Revenue"}, ATT], group_by=BY_SUBCG,
                                                              order={"by": {"key": "Revenue"}, "dir": "desc"})))
    assert r.answer_md.index("Top Client") < r.answer_md.index("LS"), r.answer_md
