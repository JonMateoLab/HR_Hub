"""ISSUE-065 (P4) on the REAL Sep FY27 close (`-m data`): the denominator of «N de M clientes con Missing Revenues» is the
number of clients /api/missing-rev lists (the same `book_rows`), and N is those over the threshold. Structural: no names."""

from __future__ import annotations

import re

import pytest

from app.api import missing_rev as MR
from tests.consulta.v4.e2e_support import ask, data_access, make_engine, q1, s

pytestmark = pytest.mark.data
CLIENT = "Master Client Level 1 Name"


def test_the_denominator_is_the_clients_of_the_missing_rev_list(real_tools):
    eng = make_engine(data_access(real_tools))
    plan = q1(s("conteo", population={"kind": "dim", "name": CLIENT},
                condition={"op": "cmp", "measure": {"key": "Missing Revenues"}, "cmp": ">", "threshold": {"number": "n1"}}))  # fmt: skip
    r = ask(eng, "¿Cuántos clientes con missing rev > 100?", plan)
    m = re.match(r"(\d+) de (\d+) clientes con Missing Revenues cumplen", r.answer_md)
    assert m, r.answer_md.splitlines()[0]
    st = real_tools.state
    per_client: dict[str, float] = {}
    for b in MR.book_rows(st.repo, st.repo.current_load_id()):
        per_client[b.client] = per_client.get(b.client, 0.0) + b.missing_revenue
    assert int(m.group(2)) == len(per_client)  # the list /api/missing-rev serves
    assert int(m.group(1)) == sum(1 for v in per_client.values() if v > 100.0)
