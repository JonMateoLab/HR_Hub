"""Golden G25 (decision of the controller): when the user asks for N items, N are shown; the default limit of five never overrides a stated
count (the plan must carry it: a count the plan ignores is rejected by QV-05), and a default cut that would hide exactly ONE row is no cut at all (it saves nothing and loses a name)."""

from __future__ import annotations

import pytest

from tests.consulta.v4.e2e_support import REV, ask, data_access, make_engine, q1, s
from tests.consulta.v4.outputs.test_outputs import SUBCG

OK = ("verified", "verified_with_assumption")


def _rank(**kw):
    return q1(s("ranking", measures=[REV], group_by=SUBCG, order={"by": REV, "dir": "desc"}, **kw))


def _rows(md: str) -> int:
    return sum(1 for ln in md.splitlines() if ln.startswith("- ") and "k$" in ln)


@pytest.mark.parametrize(
    "q", ["Los dos Sub-CG con más Revenue", "los 2 Sub-CG con más Revenue", "Dame dos Sub-CG por Revenue"]
)
def test_a_stated_count_is_the_number_shown(tools, q):
    eng = make_engine(data_access(tools))
    r = ask(eng, q, _rank(limit=2))
    assert r.meta["outcome"] in OK, r.answer_md
    assert _rows(r.answer_md) == 2, r.answer_md


def test_without_a_stated_count_the_default_applies(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "Los Sub-CG con más Revenue", _rank())
    assert _rows(r.answer_md) == 3, (
        r.answer_md
    )  # synthetic close: 3 Sub-CG with activity, under the default of 5


def test_a_default_cut_that_hides_one_row_shows_it():
    from app.agents.consulta.v4.execute.postops import hidden_by_default_cut

    assert hidden_by_default_cut(6, 5) is False  # 6 rows: show all six
    assert hidden_by_default_cut(7, 5) is True
    assert hidden_by_default_cut(3, 5) is False


@pytest.mark.data
def test_six_groups_under_the_default_cut_are_all_listed(real_tools):
    eng = make_engine(data_access(real_tools))
    plan = q1(
        s(
            "ranking",
            measures=[{"key": "Missing Revenues"}],
            group_by=[{"kind": "dim", "name": "Service Group"}],
            order={"by": {"key": "Missing Revenues"}, "dir": "desc"},
        )
    )
    r = ask(eng, "¿En qué Service Groups hay Missing Revenue?", plan)
    assert r.meta["outcome"] in OK, r.answer_md
    assert "BPMS" in r.answer_md and "Muestro" not in r.answer_md, (
        r.answer_md
    )  # six groups: none hidden in «el resto»
