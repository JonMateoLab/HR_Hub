"""Trait 2 of the v2 -> v4 merge: a follow-up that changes ONE thing (the metric, or its comparison) keeps the rest of the
previous answer: the perimeter, the comparison base and its form. Recogniser lane: typed states and reader-shaped mentions."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.qpl import load_catalog
from app.agents.consulta.v4.qpl.patch import apply_patch
from app.agents.consulta.v4.qpl.schema import Query
from app.agents.consulta.v4.state.patches import Patch, recognize_followup
from tests.consulta.v4.state.helpers import CLIENT, bound, convo, filt, m_metric, q

CAT = load_catalog()
SALES = {"key": "Sales"}
REV = {"key": "Revenue"}
SALES_PLAN_PCT = {"key": "Sales", "vs": {"base": "plan", "form": "pct"}}
REV_PLAN_PCT = {"key": "Revenue", "vs": {"base": "plan", "form": "pct"}}
SANOFI = filt(CLIENT, "SANOFI")


def rec(text, state, *ms):
    return recognize_followup(q(text, *ms), state)


def out_of(r, state) -> Query:
    return (
        r.plan
        if isinstance(r.plan, Query)
        else apply_patch(state.focus.query, r.plan, state=state, catalog=CAT)
    )


def state_of(*measures, perimeter=SANOFI, output="valor"):
    return convo(bound(output, measures=list(measures), perimeter=perimeter))


# ---------------------------------------------------------------- K50: «¿Y su plan?» after a corrected metric
@pytest.mark.parametrize("text", ["¿Y su plan?", "¿y contra plan?", "¿Y frente al plan?", "¿y el plan?"])
def test_k50_the_plan_of_what_is_on_the_page_keeps_metric_and_perimeter(text):
    st = state_of(SALES)
    r = rec(text, st)
    assert r is not None and r.row == "vs", text
    s = out_of(r, st).steps[0]
    assert {m.key for m in s.measures} <= {"Sales", "Sales Plan"} and any(
        m.vs and m.vs.base == "plan" for m in s.measures
    )
    assert s.perimeter == state_of(SALES).focus.query.steps[0].perimeter


@pytest.mark.parametrize("text, shows_amount", [("¿Y su plan?", True), ("¿y el plan?", True), ("¿y contra plan?", False), ("¿Y frente al plan?", False)])
def test_k50_the_plan_asked_as_a_noun_also_shows_the_plan_amount(text, shows_amount):
    st = state_of(SALES)
    s = out_of(rec(text, st), st).steps[0]
    assert any(m.key == "Sales Plan" and m.vs is None for m in s.measures) is shows_amount


def test_k50_the_year_before_with_the_same_possessive():
    st = state_of(REV)
    r = rec("¿Y su año pasado?", st)
    assert r is not None and r.row == "vs"
    assert any(m.vs and m.vs.base == "lfy" for m in out_of(r, st).steps[0].measures)


# ---------------------------------------------------------------- K71: the comparison and the form travel with the metric
def test_k71_in_revenue_keeps_the_comparison_and_the_form():
    st = state_of(SALES_PLAN_PCT, perimeter={"op": "all"})
    r = rec("¿Y en Revenue?", st, m_metric("m1", "Revenue", "Revenue"))
    assert r is not None and r.row == "measure"
    (m,) = out_of(r, st).steps[0].measures
    assert (m.key, m.vs.base, m.vs.form) == ("Revenue", "plan", "pct")


def test_the_metric_swap_keeps_every_measure_of_the_page_in_its_own_form():
    st = state_of(SALES, {"key": "Sales", "vs": {"base": "plan", "form": "abs"}}, SALES_PLAN_PCT)
    r = rec("¿Y en Revenue?", st, m_metric("m1", "Revenue", "Revenue"))
    forms = {(m.key, m.vs.form if m.vs else None) for m in out_of(r, st).steps[0].measures}
    assert forms == {("Revenue", None), ("Revenue", "abs"), ("Revenue", "pct")}


# ---------------------------------------------------------------- K60: the perimeter now in focus is the one the metric is read in
def test_k60_the_margin_is_read_in_the_perimeter_the_corrections_left_in_focus():
    cluster = {"op": "filter", "dim": "Cluster", "values": ["Industrial Equipment"]}
    st = state_of(REV, perimeter=cluster)
    r = rec("¿Y el margen?", st, m_metric("m1", "margen", "CCI%"))
    assert r is not None and r.row == "measure"
    s = out_of(r, st).steps[0]
    assert s.measures[0].key == "CCI%" and s.perimeter == st.focus.query.steps[0].perimeter


# ---------------------------------------------------------------- K67: a metric with no plan loses the comparison, and VC-16 says so
def test_k67_backlog_has_no_plan_so_the_swap_drops_it_and_the_verifier_must_declare_it():
    st = state_of(REV_PLAN_PCT, perimeter=filt("Cluster", "Pharma"))
    r = rec(
        "¿Y el backlog del año en curso?",
        st,
        m_metric("m1", "backlog del año en curso", "Current FY Backlog"),
    )
    assert r is not None and r.row == "measure" and isinstance(r.plan, Patch)
    (m,) = out_of(r, st).steps[0].measures
    assert (
        m.key == "Current FY Backlog" and m.vs is None
    )  # the verifier (VC-16 follow_up_vs_unavailable) declares it
