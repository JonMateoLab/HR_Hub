"""Trait 6 of the v2 -> v4 merge: «mejor o peor», «quién cumple mejor» and the value-threshold exclusion.

The winner of a `comparar` follows its FIRST measure, so a verdict about the plan must LEAD with the relative variation
(a % does not favour size); and «quitando los clientes de menos de 100 k$» is a two-step plan: the clients that meet the
threshold in the perimeter in force, then the same figures over exactly those. Texts from cset-design K33, K37, K41."""

from __future__ import annotations

from app.agents.consulta.v4.qpl import load_catalog
from app.agents.consulta.v4.qpl.patch import apply_patch
from app.agents.consulta.v4.qpl.schema import PRef, Query
from app.agents.consulta.v4.state.patches import PatchQuestion, recognize_followup
from tests.consulta.v4.state.helpers import (
    CLIENT,
    REV,
    REV_PLAN_ABS,
    REV_PLAN_PCT,
    Nm,
    bound,
    convo,
    filt,
    m_client,
    m_metric,
)

CAT = load_catalog()


def rec(text, state, *ms, numbers=()):
    return recognize_followup(PatchQuestion(text=text, mentions=tuple(ms), numbers=tuple(numbers)), state)


def out_of(r, state) -> Query:
    return r.plan if isinstance(r.plan, Query) else apply_patch(state.focus.query, r.plan, state=state, catalog=CAT)


# ---------------------------------------------------------------- K33 #2: «¿Mejor o peor que Amadeus?» after «comparado con el plan»
def test_k33_better_or_worse_after_the_plan_comparison_decides_by_the_relative_variation():
    st = convo(bound("valor", measures=[REV, REV_PLAN_ABS], perimeter=filt(CLIENT, "AIRBUS GROUP")))
    r = rec("¿Mejor o peor que Amadeus?", st, m_client("m1", "Amadeus", "AMADEUS"))
    s = r.plan.steps[0]
    lead = s.measures[0]
    assert s.sides.winner == "max" and lead.key == "Revenue" and lead.vs is not None
    assert (lead.vs.base, lead.vs.form) == ("plan", "pct")  # the winner follows the first measure: a % vs plan
    assert s.order.by == lead
    assert {(m.key, m.vs.form if m.vs else None) for m in s.measures} >= {("Revenue", None), ("Revenue", "abs")}


def test_better_or_worse_with_a_percentage_already_on_the_page_leads_with_it():
    st = convo(bound("valor", measures=[REV, REV_PLAN_ABS, REV_PLAN_PCT], perimeter=filt(CLIENT, "A")))
    r = rec("¿Mejor o peor que Amadeus?", st, m_client("m1", "Amadeus", "AMADEUS"))
    assert r.plan.steps[0].measures[0] == REV_PLAN_PCT_SPEC()


def REV_PLAN_PCT_SPEC():
    from app.agents.consulta.v4.qpl.schema import MeasureSpec, Vs

    return MeasureSpec(key="Revenue", vs=Vs(base="plan", form="pct"))


# ---------------------------------------------------------------- K37 #2: «¿Quién cumple mejor?»
def cmp_state(*measures):
    return convo(bound("comparar", measures=list(measures or [REV, REV_PLAN_ABS, REV_PLAN_PCT]),
                       sides={"perimeters": [filt("Segment", "MM-PRD"), filt("Sub-CG", "Top Client")], "winner": "none"}))  # fmt: skip


def test_k37_who_meets_the_plan_better_moves_the_winner_to_the_attainment_of_the_plan():
    st = cmp_state()
    for text, d in (("¿Quién cumple mejor?", "max"), ("¿Y quién va peor?", "min"), ("¿Cuál cumple mejor?", "max")):
        r = rec(text, st)
        assert r is not None and r.row == "which_of_two", text
        s = out_of(r, st).steps[0]
        assert s.sides.winner == d and (s.measures[0].vs.base, s.measures[0].vs.form) == ("plan", "pct"), text
        assert s.order.by == s.measures[0]


def test_which_of_the_two_also_leads_with_the_measure_it_decides_by():
    st = cmp_state(REV, REV_PLAN_ABS)
    r = rec("¿Cuál de los dos va peor?", st)
    s = out_of(r, st).steps[0]
    assert s.sides.winner == "min" and s.measures[0] == s.order.by and s.measures[0].vs is not None


def test_who_meets_better_with_no_comparison_in_context_is_not_guessed():
    st = convo(bound("valor", measures=[REV, REV_PLAN_ABS], perimeter=filt(CLIENT, "A")))
    assert rec("¿Quién cumple mejor?", st) is None


# ---------------------------------------------------------------- K41 #3: «quitando los clientes de menos de 100 k$ de revenue»
# no earlier exclusion: with one the tool ASKS keep-or-drop first (test_wpr_exclusion_clarify.py, decisión del controller 2026-11-03)
PHARMA = filt("Cluster", "Pharma")
TEXT = "¿Y quitando los clientes de menos de 100 k$ de revenue?"


def threshold_turn(text=TEXT, unit="k$", value=100.0):
    st = convo(bound("valor", measures=[{"key": "CCI%"}], perimeter=PHARMA))
    return st, rec(text, st, m_metric("m1", "revenue", "Revenue"), numbers=(Nm("n1", value, unit),))


def test_k41_3_excluding_the_clients_under_a_value_is_two_steps_the_clients_that_meet_it_then_the_figure_over_them():
    st, r = threshold_turn()
    assert r is not None and r.row == "exclude_below" and isinstance(r.plan, Query)
    first, second = r.plan.steps
    assert (first.output, first.group_by[0].name, first.perimeter) == ("ranking", CLIENT, st.focus.query.steps[0].perimeter)
    c = first.condition
    assert (c.measure.key, c.cmp, c.threshold.number) == ("Revenue", ">=", "n1") and first.limit is None
    assert second.output == "valor" and [m.key for m in second.measures] == ["CCI%"]
    inside, ref = second.perimeter.args  # those clients INSIDE the perimeter in force, not all their activity
    assert inside == first.perimeter and isinstance(ref, PRef) and ref.ref.step == "s1" and r.plan.show == ("s2",)
    assert r.assumptions and "100" in r.assumptions[0] and "k$" in r.assumptions[0]


def test_the_threshold_exclusion_reads_a_long_question_as_a_follow_up():
    assert len(TEXT.split()) > 8  # the 8-token precondition is relaxed for this one shape only
    assert threshold_turn()[1] is not None


def test_more_than_a_value_keeps_the_clients_at_or_under_it():
    _st, r = threshold_turn("¿Y quitando los clientes de más de 100 k$ de revenue?")
    assert r.plan.steps[0].condition.cmp == "<="


def test_a_threshold_with_no_measure_named_is_not_guessed():
    st = convo(bound("valor", measures=[{"key": "CCI%"}], perimeter=PHARMA))
    assert rec("¿Y quitando los clientes de menos de 100 k$?", st, numbers=(Nm("n1", 100.0, "k$"),)) is None


def test_other_phrasings_of_the_same_exclusion():
    for text in ("Sin los clientes de menos de 100 k$ de revenue", "quita los clientes por debajo de 100 k$ de revenue"):
        assert threshold_turn(text)[1] is not None, text
