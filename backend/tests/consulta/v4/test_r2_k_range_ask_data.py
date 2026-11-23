"""ISSUE-090 on the REAL close (`-m data`), structural: «a menos de 100k del plan» asks, and the two picks equal the engine's own
counts: pick 1 = clients under the plan minus those at or under -100 k$; pick 2 = clients under +100 k$ minus those at or under -100 k$."""

from __future__ import annotations

import pytest

from tests.consulta.v4.e2e_support import ask
from tests.consulta.v4.test_r2_j_range_data import (
    DEV,
    OK,
    POP,
    _cmp,
    _count,
    _n,
    data_access,
    make_engine,
    mention,
    q1,
    s,
)

pytestmark = pytest.mark.data
Q = "de los clientes del bloque NS cuantos tienen Sales a menos de 100k del plan?"


def _held(real_tools):
    eng = make_engine(data_access(real_tools))
    r = ask(eng, Q, q1(s("conteo", measures=[DEV], population=POP, perimeter=mention("m1"), condition=_cmp("<", {"number": "n1"}))))
    assert r.meta["outcome"] == "clarify" and not r.verified, r.answer_md
    return eng, r


def _pick(eng, r, text):
    r = ask(eng, text, state=r.meta["state_json"])
    assert r.meta["outcome"] in OK, r.answer_md
    return r


def test_the_two_picks_equal_the_direct_engine_counts(real_tools):
    eng, r = _held(real_tools)
    one, two = _pick(eng, r, "La 1"), _pick(eng, r, "La 2")
    under_plan = _count(real_tools, "de los clientes del bloque NS cuantos tienen Sales vs plan < 0 k$?", _cmp("<", {"number": "n1"}))
    under_100 = _count(real_tools, "de los clientes del bloque NS cuantos tienen Sales vs plan <= -100 k$?", _cmp("<=", {"number": "n1"}))
    under_plus = _count(real_tools, "de los clientes del bloque NS cuantos tienen Sales vs plan < 100 k$?", _cmp("<", {"number": "n1"}))
    assert _n(one.answer_md) == _n(under_plan.answer_md) - _n(under_100.answer_md)
    assert _n(two.answer_md) == _n(under_plus.answer_md) - _n(under_100.answer_md)
