"""Decision of the controller (2026-11-05, golden G13 G21 G27): an answer against the plan or last year ALWAYS shows that reference value on the
same line as actual and deviation: «2.350,00 k$ frente a plan 2.750,00 k$ (−400,00 k$, −14,55 %)». Last year keeps the k€ basis and the
«sin convertir» note. Synthetic close: Revenue 2350, plan 2750, Revenue Restated 2585, Prior Year 2115."""

from __future__ import annotations

import pytest

from tests.consulta.v4.e2e_support import REV, VS, ask, data_access, make_engine, q1, s

OK = ("verified", "verified_with_assumption")


def _ask(tools, q, *measures):
    eng = make_engine(data_access(tools))
    r = ask(eng, q, q1(s(measures=list(measures))))
    assert r.meta["outcome"] in OK, r.answer_md
    return r


@pytest.mark.parametrize(
    "q", ["¿Cómo va el Revenue frente al plan?", "Revenue vs plan", "Revenue contra el plan, por favor"]
)
def test_plan_value_sits_between_actual_and_deviation(tools, q):
    r = _ask(
        tools,
        q,
        REV,
        {"key": "Revenue", "vs": VS("plan", "abs")},
        {"key": "Revenue", "vs": VS("plan", "pct")},
    )
    assert "2.350,00 k$ frente a plan 2.750,00 k$ (−400,00 k$, −14,55 %)" in r.answer_md, r.answer_md


def test_the_deviation_asked_alone_is_completed_and_shows_the_plan(tools):
    r = _ask(tools, "Revenue vs plan en k$", REV, {"key": "Revenue", "vs": VS("plan", "abs")})
    assert "2.350,00 k$ frente a plan 2.750,00 k$ (−400,00 k$, −14,55 %)" in r.answer_md, r.answer_md


def test_last_year_shows_its_value_in_k_eur_and_keeps_the_basis_note(tools):
    r = _ask(
        tools,
        "Revenue vs año pasado",
        REV,
        {"key": "Revenue", "vs": VS("lfy", "abs")},
        {"key": "Revenue", "vs": VS("lfy", "pct")},
    )
    assert "frente al año pasado 2.115,00 k€ (+470,00 k€, +22,22 %)" in r.answer_md, r.answer_md
    assert "sin convertir" in r.answer_md, r.answer_md


def test_a_plain_value_has_no_reference(tools):
    r = _ask(tools, "Revenue", REV)
    assert "frente a plan" not in r.answer_md and "año pasado" not in r.answer_md, r.answer_md


def test_the_operations_variant_has_no_plan_value_that_would_not_reconcile(tools):
    ops = {"key": "Revenue", "variant": "operations", "vs": VS("plan", "abs")}
    r = _ask(tools, "Revenue vs plan en Operations", REV, ops)
    assert "frente a plan 2.750,00" not in r.answer_md, r.answer_md


def test_a_margin_deviation_shows_the_plan_margin_too(tools):
    # margins in pp were left out by b53b35e; the decision says always (ISSUE-158, test_bank_margin_reference_e2e.py)
    r = _ask(tools, "CCI% vs plan", {"key": "CCI%"}, {"key": "CCI%", "vs": VS("plan", "pp")})
    assert "−3,81 pp" in r.answer_md and "frente a plan 2" in r.answer_md, r.answer_md
