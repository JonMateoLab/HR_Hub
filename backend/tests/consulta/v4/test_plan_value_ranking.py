"""Decision of the controller (2026-11-05): a vs-plan / vs-last-year answer ALWAYS shows the reference value next to actual and deviation. Rankings
(and the detail tables that share their body): «<name>: <actual> frente a plan <plan> (<abs>, <%>)». Synthetic close: Top Client 1000 /
plan 900, LS 800 / 1000, I&S 500 / 450, «0» 50 / 400; last year (Prior Year) 900 / 720 / 450 k€."""

from __future__ import annotations

from tests.consulta.v4.e2e_support import (
    REV,
    REV_PLAN_ABS,
    REV_PLAN_PCT,
    VS,
    ask,
    data_access,
    make_engine,
    q1,
    s,
)
from tests.consulta.v4.exec_support import answer, query, step
from tests.consulta.v4.outputs.test_outputs import REPO, REV_PLAN, SUBCG

OK = ("verified", "verified_with_assumption")
LFY_ABS = {"key": "Revenue", "vs": VS("lfy", "abs")}
LFY_PCT = {"key": "Revenue", "vs": VS("lfy", "pct")}


def _rank(tools, ms, by, d="desc", out="ranking", question="Sub-CG por revenue frente a la referencia", **kw):
    eng = make_engine(data_access(tools))
    r = ask(eng, question, q1(s(out, measures=ms, group_by=SUBCG, order={"by": by, "dir": d}, **kw)))
    assert r.meta["outcome"] in OK, r.answer_md
    return r


def test_each_row_shows_actual_plan_and_both_deviations(tools):
    r = _rank(tools, [REV, REV_PLAN_ABS, REV_PLAN_PCT], REV)
    assert "- Top Client: 1.000,00 k$ frente a plan 900,00 k$ (+100,00 k$, +11,11 %)" in r.answer_md, (
        r.answer_md
    )
    assert "- LS: 800,00 k$ frente a plan 1.000,00 k$ (−200,00 k$, −20,00 %)" in r.answer_md, r.answer_md
    assert "- I&S: 500,00 k$ frente a plan 450,00 k$ (+50,00 k$, +11,11 %)" in r.answer_md, r.answer_md


def test_the_deviation_asked_alone_still_shows_actual_and_plan(tools):
    r = _rank(tools, [REV_PLAN_ABS], REV_PLAN_ABS, "abs")
    assert "- LS: 800,00 k$ frente a plan 1.000,00 k$ (−200,00 k$)" in r.answer_md, r.answer_md
    assert "- I&S: 500,00 k$ frente a plan 450,00 k$ (+50,00 k$)" in r.answer_md, r.answer_md


def test_a_list_ordered_by_a_pct_keeps_the_pct_visible(tools):
    r = _rank(
        tools, [REV_PLAN_PCT], REV_PLAN_PCT, "asc", question="Sub-CG por revenue frente al plan en %"
    )  # an order by % is kept when % is asked (orderform)
    assert "- LS: 800,00 k$ frente a plan 1.000,00 k$ (−20,00 %)" in r.answer_md, r.answer_md


def test_last_year_value_is_in_k_eur_and_keeps_the_basis_note(tools):
    r = _rank(tools, [REV, LFY_ABS, LFY_PCT], REV)
    assert "- Top Client: 1.000,00 k$ frente al año pasado 900,00 k€ (+200,00 k€, +22,22 %)" in r.answer_md, (
        r.answer_md
    )
    assert "sin convertir" in r.answer_md, r.answer_md


def test_the_detail_table_has_a_plan_column_and_its_total():
    od, _ = answer(REPO, query(step(output="valor", measures=[REV, REV_PLAN], group_by=SUBCG)))
    facts = {f.id: f for f in od.facts}
    tb = od.data["table"]
    col = next(c for c in tb["columns"] if c["label"] == "Revenue · plan")
    assert {facts[r["values"][col["key"]]].display for r in tb["rows"]} >= {
        "900,00 k$",
        "1.000,00 k$",
        "450,00 k$",
    }
    assert facts[tb["total"][col["key"]]].display == "2.750,00 k$"  # the engine's plan of the whole perimeter


def test_a_table_of_last_year_has_its_column_in_k_eur():
    od, _ = answer(REPO, query(step(output="valor", measures=[REV, LFY_ABS], group_by=SUBCG)))
    tb = od.data["table"]
    assert any(c["label"] == "Revenue · año pasado" and c["unit"] == "k€" for c in tb["columns"]), tb[
        "columns"
    ]


def test_the_operations_variant_has_no_plan_value(tools):
    ops = {"key": "Revenue", "variant": "operations", "vs": VS("plan", "abs")}
    r = _rank(tools, [ops], ops, "abs")
    assert "frente a plan 1.000,00" not in r.answer_md, r.answer_md
    od, _ = answer(REPO, query(step(output="valor", measures=[REV, ops], group_by=SUBCG)))
    assert all(c["label"] != "Revenue · plan" for c in od.data["table"]["columns"])


def test_a_margin_in_pp_has_no_plan_value():
    pp = {"key": "CCI%", "vs": VS("plan", "pp")}
    od, _ = answer(
        REPO, query(step(output="ranking", measures=[pp], group_by=SUBCG, order={"by": pp, "dir": "asc"}))
    )
    assert not any("plan" in c["label"] for c in od.data.get("table", {"columns": []})["columns"])
    assert all("frente a plan" not in str(s) for s in od.body), od.body


def test_a_plain_ranking_has_no_reference(tools):
    r = _rank(tools, [REV], REV)
    assert "frente a plan" not in r.answer_md and "año pasado" not in r.answer_md, r.answer_md
