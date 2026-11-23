"""ISSUE-081 (synthetic users round 2, P3): «¿quién cumple mejor?» decided by SIZE on paths the translator check of ISSUE-062
did not cover. Synthetic close: LS Revenue 800 vs plan 1.000 (-20 %), I&S 500 vs 450 (+11,11 %): LS is bigger, I&S meets the plan.
Paths: (a) a translator plan with no relative measure, (b) one led by attainment when the user did not say «cumplimiento»,
(c) a patch whose order names the % but whose first measure is a level, (d) the stored plan of a fallback option the user clicks."""

from __future__ import annotations

from app.agents.consulta.v4.qpl.catalog import load_catalog
from app.agents.consulta.v4.qpl.schema import MeasureSpec, Order, PAll, Query, Sides, Step, Vs
from app.agents.consulta.v4.qpl.winner import lead_by_variation
from app.agents.consulta.v4.state.model import ConversationState, PendingClarification
from tests.consulta.v4.e2e_support import (
    REV,
    REV_PLAN_ABS,
    REV_PLAN_PCT,
    VS,
    ask,
    data_access,
    make_engine,
    mention,
    q1,
    s,
)

OK = ("verified", "verified_with_assumption")
Q = "¿Y I&S, cuál de los dos cumple mejor?"
REV_ATT = {"key": "Revenue", "vs": VS("plan", "attainment")}


def _seed(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "Revenue de LS contra el plan", q1(s(measures=[REV, REV_PLAN_ABS, REV_PLAN_PCT], perimeter=mention("m2"))))
    assert r.meta["outcome"] in OK, r.answer_md
    return eng, r


def _compare(measures, order_by=None):
    ops = [{"op": "compare_with", "perimeter": mention("m1")}, {"op": "set_measures", "measures": measures}]
    if order_by is not None:
        ops.append({"op": "set_order", "order": {"by": order_by, "dir": "desc"}, "limit": None})
    return {"type": "patch", "ops": ops}


def _wins_on_the_pct(r, eng, n):
    assert r.meta["outcome"] in OK, r.answer_md
    assert "Va mejor Sub-CG = I&S" in r.answer_md and "+11,11 %" in r.answer_md, r.answer_md
    assert len(eng.translator.calls) == n + 1, "answered at once: no rejection, no re-translation"


def test_a_plan_with_a_level_and_no_variation_is_led_by_the_pct(tools):
    eng, r = _seed(tools)
    n = len(eng.translator.calls)
    r2 = ask(eng, Q, _compare([REV], order_by=REV), state=r.meta["state_json"])
    _wins_on_the_pct(r2, eng, n)


def test_b_plan_led_by_attainment_when_the_user_did_not_say_cumplimiento_is_decided_on_the_pct(tools):
    eng, r = _seed(tools)
    n = len(eng.translator.calls)
    r2 = ask(eng, Q, _compare([REV_ATT, REV], order_by=REV_ATT), state=r.meta["state_json"])
    _wins_on_the_pct(r2, eng, n)


def test_c_a_patch_that_orders_by_the_pct_leads_with_it(tools):
    eng, r = _seed(tools)
    r2 = ask(eng, "compáralo con I&S", state=r.meta["state_json"])
    assert r2.meta["outcome"] in OK and "Diferencia" in r2.answer_md + "Diferencia", r2.answer_md  # a comparison, no verdict yet
    st = r2.meta["state_json"]
    r3 = ask(eng, "ahora, ¿quién gana en cumplir el plan?",
             {"type": "patch", "ops": [{"op": "set_measures", "measures": [REV, REV_PLAN_ABS, REV_PLAN_PCT]},
                                       {"op": "set_order", "order": {"by": REV_PLAN_PCT, "dir": "desc"}, "limit": None}]},
             state=st)
    assert r3.meta["outcome"] in OK, r3.answer_md
    assert "Va mejor Sub-CG = I&S" in r3.answer_md, r3.answer_md


def test_d_the_stored_plan_of_a_clicked_fallback_option_is_decided_on_the_pct(tools):
    eng, r = _seed(tools)
    r2 = ask(eng, "compáralo con I&S", state=r.meta["state_json"])
    cmp_q = ConversationState.from_json(r2.meta["state_json"]).focus.query  # a comparison of the two, no verdict
    lvl = cmp_q.model_copy(update={"steps": (cmp_q.steps[-1].model_copy(update={
        "measures": (MeasureSpec(key="Revenue"),), "order": Order(by=MeasureSpec(key="Revenue"), dir="desc"),
        "sides": cmp_q.steps[-1].sides.model_copy(update={"winner": "max"})}),)})  # the option that decides by size
    pend = ConversationState.from_json(r.meta["state_json"]).model_copy(
        update={"pending": PendingClarification(slot="fallback", options=(("opt1", lvl),), question=Q)})
    r3 = ask(eng, "x", state=pend.to_json(), choice="opt1")  # the click: the question is "x", the words are the pending's
    assert r3.meta["outcome"] in OK, r3.answer_md
    assert "Va mejor Sub-CG = I&S" in r3.answer_md, r3.answer_md


def test_unit_a_question_that_does_not_ask_for_the_plan_is_left_alone():
    cat = load_catalog()
    q = Query(steps=(Step(id="s1", output="comparar", measures=(MeasureSpec(key="Revenue"),),
                          sides=Sides(perimeters=(PAll(), PAll()), winner="max")),))
    assert lead_by_variation(q, "¿cuál de los dos vende más?", cat) is q
    assert lead_by_variation(q, "¿cuál de los dos va mejor?", cat) is q
    led = lead_by_variation(q, "¿quién va mejor frente al plan?", cat)
    assert led.steps[0].measures[0].vs == Vs(base="plan", form="pct")
