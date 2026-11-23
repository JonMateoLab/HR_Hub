"""ISSUE-084 on the REAL Sep FY27 close (`-m data`), structural: no names, no literal figures. Round-2 synthetic users:
(1) «por debajo del plan en más de 100k» in a block = the clients whose deviation is under -100 k$ (it was «<0 y <100»);
(3) Mid Market «sin los clientes de menos de 100 k$ de Sales»: the plan of the clients that MEET the threshold, equal to the
total of the list of those clients (it was «all minus the listed», which kept the clients with plan and no Sales)."""

from __future__ import annotations

import re

import pytest

from tests.consulta.v4.e2e_support import CLIENT, ask, data_access, make_engine, mention, q1, s

pytestmark = pytest.mark.data
OK = ("verified", "verified_with_assumption")
DEV = {"key": "Sales", "vs": {"base": "plan", "form": "abs"}}
SALES = {"key": "Sales"}
GROUP = [{"kind": "dim", "name": CLIENT}]
NUM = r"([+−-]?[\d.]+,\d{2}) k\$"


def _to_float(txt: str) -> float:
    return float(txt.replace("−", "-").replace("+", "").replace(".", "").replace(",", "."))


def _rows(md: str) -> list[float]:
    return [_to_float(m.group(1)) for ln in md.splitlines() if ln.startswith("- ") and (m := re.search(rf"\({NUM} frente a plan\)", ln))]


def test_below_the_plan_by_more_than_100k_counts_the_deviation_under_minus_100(real_tools):
    eng = make_engine(data_access(real_tools))
    cond = {"op": "cmp", "measure": DEV, "cmp": "<", "threshold": {"number": "n1"}}
    right = q1(s("conteo", measures=[DEV], population={"kind": "dim", "name": CLIENT}, perimeter=mention("m1"), condition=cond))
    r0 = ask(eng, "de los clientes del bloque NS cuantos tienen Sales por debajo del plan en mas de 100k?", right)
    assert r0.meta["outcome"] in OK, r0.answer_md
    expected = int(re.match(r"(\d+) de", r0.answer_md).group(1))
    assert expected > 0
    eng = make_engine(data_access(real_tools))  # a fresh engine: no cache of the first answer
    bad = q1(s("conteo", measures=[DEV], population={"kind": "dim", "name": CLIENT}, perimeter=mention("m1"),
               condition={"op": "and", "args": [cond, {**cond, "threshold": {"value": 0}}]}))  # fmt: skip
    r = ask(eng, "de los clientes del bloque NS cuantos tienen Sales por debajo del plan en mas de 100k?", bad)
    assert r.meta["outcome"] in OK, r.answer_md
    m = re.match(r"(\d+) de (\d+) clientes cumplen Sales vs plan \(abs\) < −100,00 k\$\.", r.answer_md)
    assert m, r.answer_md.splitlines()[0]
    assert int(m.group(1)) == expected


def test_without_the_clients_under_100k_the_figure_equals_the_total_of_the_clients_that_meet_it(real_tools):
    eng = make_engine(data_access(real_tools))
    ge = {"op": "cmp", "measure": SALES, "cmp": ">=", "threshold": {"number": "n1"}}
    listing = q1(s("ranking", measures=[SALES, DEV], group_by=GROUP, order={"by": DEV, "dir": "asc"}, limit=None,
                   perimeter=mention("m1"), condition=ge))  # fmt: skip
    r1 = ask(eng, "lista los clientes de Mid Market con Sales >= 100 k$ y su Sales vs plan", listing)
    tot = re.search(rf"Total de los \d+, Sales vs plan \(abs\): {NUM}", r1.answer_md)
    assert tot, r1.answer_md
    listed_total = _to_float(tot.group(1))

    lt = {"op": "cmp", "measure": SALES, "cmp": "<", "threshold": {"number": "n1"}}
    first = s("ranking", "s1", measures=[SALES], group_by=GROUP, perimeter=mention("m1"), condition=lt,
              order={"by": SALES, "dir": "desc"})  # fmt: skip
    ref = {"op": "ref", "ref": {"turn": 0, "step": "s1", "select": "all"}}
    second = s("valor", "s2", measures=[SALES, DEV, {"key": "Sales", "vs": {"base": "plan", "form": "pct"}}],
               perimeter={"op": "not", "arg": ref, "within": mention("m1")})  # fmt: skip
    r = ask(eng, "Mid Market sin los clientes de menos de 100 k$ de Sales, cuánto queda vs plan?", q1(first, second, show=["s2"]))
    assert r.meta["outcome"] in OK, r.answer_md
    head = r.answer_md.splitlines()[0]
    m = re.search(rf"frente a plan [\d.]+,\d{{2}} k\$ \({NUM},", head)  # the deviation, in the brackets after the plan value
    assert m and _to_float(m.group(1)) == listed_total, (head, listed_total)
    assert "clientes con Sales ≥ 100,00 k$" in r.answer_md, r.answer_md
