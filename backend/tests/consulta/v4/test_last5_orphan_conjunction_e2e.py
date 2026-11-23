"""Qset2 S081 (v4j-nightly): «¿y los que más por encima?» as the FIRST turn read nothing and continued nothing; the translator invented Sub-CG by Revenue and the
answer was verified («Asumo Revenue»), for a question the oracle reads as a list of clients. It is now asked about, like any bare follow-up. SYNTHETIC close."""

from __future__ import annotations

import pytest

from tests.consulta.v4.e2e_support import REV, ask, data_access, make_engine, q1, s


@pytest.mark.parametrize(
    "q", ["y los que más por encima?", "¿Y los que más suben?", "y los más grandes", "¿y el que más cae?"]
)
def test_a_conjunction_fragment_with_nothing_read_and_no_context_is_asked_about(tools, q):
    eng = make_engine(data_access(tools))
    r = ask(eng, q)
    assert not eng.translator.calls, r.answer_md
    assert r.meta["outcome"] == "clarify", r.answer_md
    assert "no tiene ninguna" in r.answer_md


@pytest.mark.parametrize(
    "q,plan",
    [
        ("y el Revenue de LS?", q1(s(measures=[REV]))),
        ("¿y cómo vamos?", None),
        ("Y el revenue?", q1(s(measures=[REV]))),
    ],
)
def test_a_conjunction_question_that_names_something_is_not_asked_about(tools, q, plan):
    eng = make_engine(data_access(tools))
    r = ask(eng, q, plan)
    assert "no tiene ninguna" not in r.answer_md, r.answer_md


def test_with_a_focus_the_fragment_is_a_follow_up(tools):
    eng = make_engine(data_access(tools))
    first = ask(
        eng,
        "Revenue por Sub-CG",
        q1(s("ranking", measures=[REV], group_by=[{"kind": "dim", "name": "Sub-CG"}])),
    )
    r = ask(
        eng,
        "y los que más por encima?",
        q1(s("ranking", measures=[REV], group_by=[{"kind": "dim", "name": "Sub-CG"}])),
        state=first.meta["state_json"],
    )
    assert "no tiene ninguna" not in r.answer_md, r.answer_md
