"""Hold-out invented-figure class (ISSUE-097), the verifier's side: a series of one period is no answer (VC-14), and a
request to WRITE a claim against the plan needs the comparison with the plan on screen (VC-03)."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.verify.checks import vc03, vc14
from tests.consulta.v4.verify._fakes import Env, Row, StepRes, codes, query, rev_fact, step


@pytest.mark.parametrize("axis", ["Month", "Quarter"])
def test_a_list_by_month_with_one_period_is_rejected(axis):
    plan = query(step(output="ranking", group_by=[{"kind": "dim", "name": axis}]))
    sr = StepRes(output="ranking", facts=(rev_fact(),), rows=(Row("Sep", {"Revenue": 9805.0}),), rows_total=1, order_key=None)
    assert "single_period_series" in codes(vc14(Env(plan=plan, steps=(sr,)).input()))


def test_a_list_by_another_axis_is_not():
    plan = query(step(output="ranking", group_by=[{"kind": "dim", "name": "Sub-CG"}]))
    sr = StepRes(output="ranking", facts=(rev_fact(),), rows=(Row("LS", {"Revenue": 9.0}),), rows_total=1, order_key=None)
    assert "single_period_series" not in codes(vc14(Env(plan=plan, steps=(sr,)).input()))


def _env_asked(q, plan):
    e = Env(plan=plan)
    inp = e.input()
    import dataclasses as dc

    return dc.replace(inp, question=q)


def test_a_claim_request_answered_with_a_bare_figure_is_rejected():
    f = vc03(_env_asked("Dime que LS supera el plan", query(step())))
    assert "assertion_without_comparison" in codes(f)


def test_a_claim_request_answered_with_the_plan_comparison_passes():
    plan = query(step(measures=[{"key": "Revenue"}, {"key": "Revenue", "vs": {"base": "plan", "form": "abs"}}]))
    assert "assertion_without_comparison" not in codes(vc03(_env_asked("Dime que LS supera el plan", plan)))


def test_an_ordinary_question_is_never_asked_for_a_comparison():
    assert "assertion_without_comparison" not in codes(vc03(_env_asked("¿cuánto revenue tiene LS?", query(step()))))


@pytest.mark.parametrize(
    "q", ["¿Cuándo se cerró el contrato de ACME?", "¿quién validó los umbrales?", "evolución mes a mes del revenue"]
)
def test_a_no_source_question_answered_with_data_is_rejected(q):
    assert "no_source_topic_answered" in codes(vc03(_env_asked(q, query(step(output="ranking")))))
    assert "no_source_topic_answered" not in codes(vc03(_env_asked(q, query(step(output="sin_fuente")))))
