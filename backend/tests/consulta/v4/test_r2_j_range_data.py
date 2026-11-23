"""ISSUE-088 on the REAL close (`-m data`), structural: «por debajo del plan en menos de 100k» in a block counts the clients with
-100 k$ < deviation < 0, which equals the engine's own count of the clients under the plan minus those at or under -100 k$."""

from __future__ import annotations

import re

import pytest

from tests.consulta.v4.e2e_support import CLIENT, ask, data_access, make_engine, mention, q1, s

pytestmark = pytest.mark.data
OK = ("verified", "verified_with_assumption")
DEV = {"key": "Sales", "vs": {"base": "plan", "form": "abs"}}
POP = {"kind": "dim", "name": CLIENT}


def _cmp(op, threshold):
    return {"op": "cmp", "measure": DEV, "cmp": op, "threshold": threshold}


def _n(md: str) -> int:
    return int(re.match(r"(\d+) de \d+ clientes", md).group(1))


def _count(real_tools, question, cond):
    eng = make_engine(data_access(real_tools))  # a fresh engine each: no cache of another answer
    r = ask(eng, question, q1(s("conteo", measures=[DEV], population=POP, perimeter=mention("m1"), condition=cond)))
    assert r.meta["outcome"] in OK, r.answer_md
    return r


def test_the_range_count_equals_the_direct_engine_count_of_the_rows_in_that_range(real_tools):
    rng = _count(real_tools, "de los clientes del bloque NS cuantos tienen Sales por debajo del plan en menos de 100k?",
                 {"op": "and", "args": [_cmp(">", {"number": "n1"}), _cmp("<", {"value": 0})]})  # fmt: skip
    m = re.match(r"(\d+) de (\d+) clientes cumplen Sales vs plan \(abs\) entre −100,00 k\$ y 0,00 k\$\.", rng.answer_md)
    assert m, rng.answer_md.splitlines()[0]
    under_plan = _count(real_tools, "de los clientes del bloque NS cuantos tienen Sales vs plan < 0 k$?", _cmp("<", {"number": "n1"}))
    under_100 = _count(real_tools, "de los clientes del bloque NS cuantos tienen Sales vs plan <= -100 k$?", _cmp("<=", {"number": "n1"}))
    assert int(m.group(1)) == _n(under_plan.answer_md) - _n(under_100.answer_md)
    assert int(m.group(1)) > 0  # a real range, not 0 = 0
