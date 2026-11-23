"""ISSUE-085 on the real close (`-m data`): «ese cliente en total, su sales y backlog» after Sanofi is Sanofi's Sales and backlog for the
whole close (never the company top-5); «compara mi bloque con JC» after a list is the user's block against JC."""

from __future__ import annotations

import pytest

from tests.consulta.v4.e2e_support import REV, ask, data_access, make_engine, mention, q1, s

pytestmark = pytest.mark.data
OK = ("verified", "verified_with_assumption")


def test_that_client_in_total_is_sanofi_sales_and_backlog(real_tools):
    eng = make_engine(data_access(real_tools))
    r = ask(eng, "Sanofi: como va en total?", q1(s(measures=[REV], perimeter=mention("m1"))))
    assert r.meta["outcome"] in OK, r.answer_md
    n = len(eng.translator.calls)
    r2 = ask(eng, "y ese cliente en total, su sales y backlog?", state=r.meta["state_json"])
    assert len(eng.translator.calls) == n, "deterministic: no LLM"
    assert r2.meta["outcome"] in OK and "SANOFI" in r2.answer_md.upper(), r2.answer_md
    assert "Sales" in r2.answer_md and "Backlog" in r2.answer_md, r2.answer_md
    assert "GRIFOLS" not in r2.answer_md.upper() and "AIRBUS" not in r2.answer_md.upper(), r2.answer_md  # not the company top-5
