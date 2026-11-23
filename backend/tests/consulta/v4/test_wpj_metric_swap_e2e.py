"""Trait 2 end to end on the synthetic close: the four measured chains (K50, K60, K67, K71) as far as the synthetic data goes.
The follow-up that changes the metric or its comparison is answered by the recogniser, keeps what the previous answer had,
and VC-16 has the last word when it would not (the translator path)."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.translate.backends import ReplayMiss
from tests.consulta.v4.e2e_support import REV, ask, data_access, make_engine, mention, q1, s

OK = ("verified", "verified_with_assumption")
SALES_PLAN_ABS = {"key": "Sales", "vs": {"base": "plan", "form": "abs"}}
SALES_PLAN_PCT = {"key": "Sales", "vs": {"base": "plan", "form": "pct"}}


def turn(eng, prev, text, plan=None):
    calls = len(eng.translator.calls)
    r = ask(eng, text, plan, state=prev.meta["state_json"])
    bad = {k: v for k, v in r.meta["verifier"]["checks"].items() if v == "fail"}
    assert r.meta["outcome"] in OK and not bad, (text, r.answer_md, bad)
    return r, len(eng.translator.calls) - calls


def test_k50_a_corrected_metric_then_its_plan_for_the_same_client(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "Revenue de CLIENT-A", q1(s(measures=[REV], perimeter=mention("m2"))))
    r, llm = turn(eng, r, "No, me refería a Sales.")
    assert llm == 0 and "Sales de Cliente CLIENT-A" in r.answer_md
    r, llm = turn(eng, r, "¿Y su plan?")
    assert llm == 0 and r.meta["path"] == "recognizer"
    assert "Sales de Cliente CLIENT-A" in r.answer_md and "frente a plan" in r.answer_md
    assert "Sales Plan" in r.answer_md  # «su plan» is also the plan amount, not only the variation


def test_k67_contra_plan_then_another_metric_keeps_the_plan_and_a_metric_with_none_says_so(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "Revenue de LS", q1(s(measures=[REV], perimeter=mention("m2"))))
    r, llm = turn(eng, r, "¿Y contra plan?")
    assert llm == 0 and "800,00 k$ frente a plan 1.000,00 k$ (−200,00 k$" in r.answer_md
    r, llm = turn(eng, r, "¿Y sus Sales?")
    assert llm == 0 and "Sales de Sub-CG = LS" in r.answer_md and "frente a plan" in r.answer_md
    r, llm = turn(eng, r, "¿Y el backlog del año en curso?")
    assert llm == 0 and "Current FY Backlog de Sub-CG = LS" in r.answer_md
    assert "no se compara con el plan" in r.answer_md  # declared, not silently dropped
    assert r.meta["verifier"]["checks"]["VC-16"] == "annotated"


def test_k71_the_comparison_and_the_form_survive_a_change_of_metric(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "Revenue de LS", q1(s(measures=[REV], perimeter=mention("m2"))))
    r, _ = turn(eng, r, "¿Y contra plan?")
    r, _ = turn(eng, r, "¿Y en %?")
    assert "−20,00 %" in r.answer_md
    r, llm = turn(eng, r, "¿Y en Sales?")
    assert llm == 0 and "Sales de Sub-CG = LS" in r.answer_md
    assert (
        "frente a plan" in r.answer_md and "n/s" in r.answer_md
    )  # the % form travelled (synthetic plan 0: no %)


def test_k60_the_margin_is_read_in_the_perimeter_the_swap_left_in_focus(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "Backlog de LS", q1(s(measures=[{"key": "Total Backlog"}], perimeter=mention("m2"))))
    r, llm = turn(eng, r, "¿Y ahora I&S?")
    assert llm == 0 and "Sub-CG = I&S" in r.answer_md
    r, llm = turn(eng, r, "¿Y el margen?")
    assert llm == 0 and "CCI% de Sub-CG = I&S" in r.answer_md


def test_vc16_rejects_a_translator_answer_that_forgot_the_comparison_and_the_perimeter(tools):
    """A follow-up the recognisers do not take goes to the translator, whose plan names Sales and drops the plan comparison
    and the perimeter the previous answer had. The verifier rejects it and asks for ONE re-translation (nothing recorded
    for the repair here, so the replay raises): the user never sees the answer that lost the context."""
    eng = make_engine(data_access(tools))
    r = ask(eng, "Revenue de LS", q1(s(measures=[REV], perimeter=mention("m2"))))
    r, _ = turn(eng, r, "¿Y contra plan?")
    lost = q1(s(measures=[{"key": "Sales"}], perimeter={"op": "all"}))
    with pytest.raises(ReplayMiss):
        ask(eng, "¿Y qué tal las Sales?", lost, state=r.meta["state_json"])
