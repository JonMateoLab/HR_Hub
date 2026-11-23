"""Trait 3, VC-16 on the translator path: «¿y CGS?» answered by a fresh query that forgot the plan comparison or the
measure of the previous answer is rejected; the same query keeping both is clean."""

from __future__ import annotations

from app.agents.consulta.v4.qpl import ValidationContext
from app.agents.consulta.v4.qpl.validate import MentionInfo
from app.agents.consulta.v4.verify.checks import run_checks
from tests.consulta.v4.state.helpers import bound, filt
from tests.consulta.v4.verify._fakes import Env, query, step

PLAN_ABS = {"base": "plan", "form": "abs"}
LS, CGS = filt("Sub-CG", "LS"), filt("Sub-CG", "CGS")


def vin(plan, question="¿y CGS?", *types):
    ms = {f"m{i}": MentionInfo(f"m{i}", t, None, label=t) for i, t in enumerate(types or ("dim_value",), 1)}
    focus = bound("valor", measures=[{"key": "Revenue"}, {"key": "Revenue", "vs": PLAN_ABS}], perimeter=LS)
    i = Env(plan=plan, ctx=ValidationContext(level="bound", focus=focus, mentions=ms)).input()
    return type(i)(**{**i.__dict__, "question": question, "prior_turns": 1})


def found(i):
    return [(f.kind, f.code) for f in run_checks(i) if f.check == "VC-16"]


def test_k01_the_sibling_that_dropped_the_plan_comparison_is_rejected():
    plan = query(step(measures=[{"key": "Revenue"}], perimeter=CGS))
    assert found(vin(plan)) == [("fail", "follow_up_vs_dropped")]


def test_k01_the_sibling_that_changed_the_measure_is_rejected():
    plan = query(step(measures=[{"key": "Sales", "vs": PLAN_ABS}], perimeter=CGS))
    assert found(vin(plan)) == [("fail", "follow_up_measure_dropped")]


def test_k01_the_sibling_that_keeps_measure_and_comparison_is_clean():
    plan = query(step(measures=[{"key": "Revenue"}, {"key": "Revenue", "vs": PLAN_ABS}], perimeter=CGS))
    assert found(vin(plan)) == []


def test_a_follow_up_with_an_axis_or_a_cue_is_not_a_sibling_swap():
    plan = query(step(measures=[{"key": "Revenue"}], perimeter=CGS))
    assert found(vin(plan, "¿y CGS por cliente?", "dim_value", "axis")) == []
