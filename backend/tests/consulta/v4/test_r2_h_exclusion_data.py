"""ISSUE-083 on the real close (`-m data`): the P1 and P3 chains of the synthetic users. After a limited list of Sub-CG and its
sum, «¿y sin Top Client?» asks; «Pharma sin Sanofi en Sales» planned as a new query over a Sub-CG LS focus asks."""

from __future__ import annotations

import pytest

from tests.consulta.v4.e2e_support import ask, data_access, make_engine, mention, q1, s

pytestmark = pytest.mark.data
OK = ("verified", "verified_with_assumption")
REV = {"key": "Revenue"}
REV_ABS = {"key": "Revenue", "vs": {"base": "plan", "form": "abs"}}
SALES = {"key": "Sales"}
SALES_ABS = {"key": "Sales", "vs": {"base": "plan", "form": "abs"}}
SUBCG = [{"kind": "dim", "name": "Sub-CG"}]


def test_p1_sin_top_client_after_the_list_and_its_sum_is_asked(real_tools):
    eng = make_engine(data_access(real_tools))
    r = ask(eng, "los 5 Sub-CG peores frente al plan",
            q1(s("ranking", measures=[REV, REV_ABS], group_by=SUBCG, order={"by": REV_ABS, "dir": "asc"}, limit=5)))
    assert r.meta["outcome"] in OK, r.answer_md
    r = ask(eng, "¿cuánto suman?", state=r.meta["state_json"])
    assert r.meta["outcome"] in OK, r.answer_md
    r2 = ask(eng, "¿y sin Top Client?", {"type": "patch", "ops": [{"op": "exclude", "perimeter": mention("m1")}]},
             state=r.meta["state_json"])
    assert r2.meta["outcome"] == "clarify" and not r2.verified, r2.answer_md
    assert "que te he mostrado, o del cierre entero" in r2.answer_md


def test_p3_pharma_sin_sanofi_over_a_ls_focus_planned_as_a_query_is_asked_and_keeps_sales(real_tools):
    eng = make_engine(data_access(real_tools))
    r = ask(eng, "Sub-CG LS, Sales contra el plan", q1(s(measures=[SALES, SALES_ABS], perimeter=mention("m2"))))
    assert r.meta["outcome"] in OK, r.answer_md
    plan = q1(s(measures=[SALES, SALES_ABS], perimeter={"op": "not", "arg": mention("m2"), "within": mention("m1")}))
    r2 = ask(eng, "¿y Pharma sin Sanofi cuánto queda vs plan en Sales?", plan, state=r.meta["state_json"])
    assert r2.meta["outcome"] == "clarify" and not r2.verified, r2.answer_md
    assert "dentro de LS (como antes)" in r2.answer_md, r2.answer_md
