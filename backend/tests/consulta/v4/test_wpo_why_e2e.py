"""Trait 7, «¿por qué?» after a single group compared with plan: the answer is the engine's own drivers (volume, margin,
the groups that weigh most), never an invented cause. When the comparison has no driver data (last year, k€ vs k$) it is
an honest no, not a silent empty answer."""

from __future__ import annotations

from tests.consulta.v4.e2e_support import REV, ask, data_access, make_engine, mention, q1, s

OK = ("verified", "verified_with_assumption")
SALES_PLAN = {"key": "Sales", "vs": {"base": "plan", "form": "abs"}}
REV_PLAN = {"key": "Revenue", "vs": {"base": "plan", "form": "abs"}}


def test_k48_why_after_a_single_group_against_plan_gives_its_drivers(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "Sales de CLIENT-A contra plan.", q1(s(measures=[SALES_PLAN], perimeter=mention("m2"))))
    w = ask(eng, "¿Por qué?", None, state=r.meta["state_json"])
    assert w.meta["outcome"] in OK and w.meta["path"] == "recognizer", w.answer_md
    assert "se explica por" in w.answer_md and "volumen: Revenue" in w.answer_md
    assert "Sales: 300,00 k$ frente a plan" in w.answer_md  # every figure is an engine cell, with its unit


def test_k33_why_so_far_above_plan_is_the_same_drivers_not_a_refusal(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "Revenue de CLIENT-A contra plan.", q1(s(measures=[REV_PLAN], perimeter=mention("m2"))))
    w = ask(eng, "¿Por qué va tan por encima del plan?", None, state=r.meta["state_json"])
    assert w.meta["outcome"] in OK and w.meta["path"] == "recognizer", w.answer_md
    assert "Los Service Groups que más pesan" in w.answer_md


def test_why_after_last_year_explains_over_plan_and_says_why(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "Revenue de CLIENT-A.", q1(s(measures=[REV], perimeter=mention("m2"))))
    r = ask(eng, "¿Y contra el año pasado?", None, state=r.meta["state_json"])
    w = ask(eng, "¿Por qué?", None, state=r.meta["state_json"])
    assert w.meta["outcome"] in OK and w.meta["path"] == "recognizer", w.answer_md
    assert "solo se descomponen frente al plan" in w.answer_md  # said, not a silent switch of base
    assert "se explica por" in w.answer_md  # the engine's drivers over plan (k$), never k€ mixed in
