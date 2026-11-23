"""Trait 7 of the v2 -> v4 merge (recogniser lane): the comparison base AND its unit / form in one phrase, the k€ basis of
last year, and the note that says last year lives in k€ (never converted, never mixed with k$)."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.qpl import load_catalog
from app.agents.consulta.v4.qpl.patch import apply_patch
from app.agents.consulta.v4.qpl.schema import Query
from app.agents.consulta.v4.state.patches import recognize_followup
from tests.consulta.v4.state.helpers import CLIENT, bound, convo, filt, m_metric, q

CAT = load_catalog()
SANOFI = filt(CLIENT, "SANOFI")
SALES_PLAN = {"key": "Sales", "vs": {"base": "plan", "form": "abs"}}
CCI = {"key": "CCI%"}
REV = {"key": "Revenue"}


def state_of(*measures, perimeter=SANOFI, output="valor"):
    return convo(bound(output, measures=list(measures), perimeter=perimeter))


def out_of(r, state) -> Query:
    return (
        r.plan
        if isinstance(r.plan, Query)
        else apply_patch(state.focus.query, r.plan, state=state, catalog=CAT)
    )


def vs_of(query):
    return next((m.vs for m in query.steps[0].measures if m.vs is not None), None)


def rec(text, state, *ms):
    return recognize_followup(q(text, *ms), state)


def test_en_puntos_is_the_pp_form_of_the_margin_comparison():
    st = state_of({"key": "CCI%", "vs": {"base": "plan", "form": "bps"}})
    for text in ("¿y en puntos?", "¿en puntos porcentuales?"):
        r = rec(text, st)
        assert r is not None and r.row == "form", text
        assert vs_of(out_of(r, st)).form == "pp"


def test_k10_percentage_form_of_the_plan_comparison():
    st = state_of(SALES_PLAN)
    r = rec("¿en porcentaje?", st)
    assert r is not None and r.row == "form"
    assert vs_of(out_of(r, st)).form == "pct"


def test_k11_plan_in_points_in_one_phrase():
    st = state_of(CCI)
    r = rec("¿y contra plan, en puntos?", st)
    assert r is not None and r.row == "vs"
    vs = vs_of(out_of(r, st))
    assert (vs.base, vs.form) == ("plan", "pp")


def test_plan_in_k_dollars_is_the_amount_form():
    st = state_of(REV)
    r = rec("¿y contra plan, en k$?", st)
    vs = vs_of(out_of(r, st))
    assert (vs.base, vs.form) == ("plan", "abs")


def test_plan_in_k_euros_has_no_basis_and_is_left_to_the_translator():
    assert rec("¿y contra plan, en k€?", state_of(REV)) is None


def test_k10_prior_year_of_a_k_dollar_measure_says_it_is_in_k_euros():
    st = state_of(SALES_PLAN)
    r = rec("¿y frente al año pasado?", st)
    assert r is not None and r.row == "vs"
    assert any("k€" in a and "sin convertir" in a for a in r.assumptions)


def test_prior_year_of_a_margin_needs_no_currency_note():
    r = rec("¿y contra el año pasado?", state_of(CCI))
    assert r is not None and not r.assumptions


@pytest.mark.parametrize(("key", "gilc"), [("Revenue", "Rev GILC%"), ("Sales", "Sales GILC%")])
def test_k11_revenue_against_last_year_in_k_euros_is_the_restated_basis(key, gilc):
    st = state_of(CCI)
    r = rec(
        "¿y el revenue contra el año pasado, en k€?".replace("revenue", key.lower()),
        st,
        m_metric("m1", key.lower(), key),
    )
    assert r is not None and r.row == "vs", key
    keys = [m.key for m in out_of(r, st).steps[0].measures]
    assert keys == [f"{key} Restated", f"{key} Prior Year", f"{key} B/(W) LFY", gilc]
    assert all(CAT.effective_unit(k, None) in ("k€", "ratio") for k in keys)  # never a k$ figure next to them
    assert any("k€" in a for a in r.assumptions)


def test_last_year_in_k_euros_for_a_margin_is_not_invented():
    st = state_of(CCI)
    assert rec("¿y el margen contra el año pasado, en k€?", st, m_metric("m1", "margen", "CCI%")) is None


def test_the_metric_can_be_left_out_when_the_focus_already_has_it():
    st = state_of(REV)
    r = rec("¿y contra el año pasado, en k€?", st)
    assert r is not None
    assert [m.key for m in out_of(r, st).steps[0].measures][0] == "Revenue Restated"


def test_pct_of_last_year_is_the_gilc():
    st = state_of(REV)
    r = rec("¿y contra el año pasado, en %?", st)
    vs = vs_of(out_of(r, st))
    assert (vs.base, vs.form) == ("lfy", "pct")
