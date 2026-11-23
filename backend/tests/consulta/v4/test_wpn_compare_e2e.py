"""Trait 6 end to end on the synthetic close (K33, K37, K41): the verdict of a comparison follows the relative variation
vs plan (never the size), «¿quién cumple mejor?» answers it, and a value-threshold exclusion is the engine's two steps.
No model call anywhere; the synthetic close: LS Revenue 800 vs plan 1.000 (-20 %), I&S 500 vs 450 (+11,11 %)."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.translate.backends import ReplayMiss
from tests.consulta.v4.e2e_support import REV, REV_PLAN_PCT, ask, data_access, make_engine, mention, q1, s

OK = ("verified", "verified_with_assumption")


def turn(eng, prev, text):
    n = len(eng.translator.calls)
    r = ask(eng, text, state=prev.meta["state_json"])
    bad = {k: v for k, v in r.meta["verifier"]["checks"].items() if v == "fail"}
    assert r.meta["outcome"] in OK and not bad and len(eng.translator.calls) == n, (text, r.answer_md, bad)
    return r


def test_k33_better_or_worse_than_another_decides_by_the_plan_not_by_size(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "Revenue de LS", q1(s(measures=[REV], perimeter=mention("m2"))))
    r = turn(eng, r, "¿Y comparado con el plan?")
    r = turn(eng, r, "¿Mejor o peor que I&S?")
    assert "Va mejor Sub-CG = I&S" in r.answer_md  # LS is the bigger one (800 vs 500) and the worse against plan
    assert "−20,00 %" in r.answer_md and "+11,11 %" in r.answer_md


def test_k37_who_meets_the_plan_better_is_answered_after_the_comparison(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "Revenue de Mid Market contra plan, en %", q1(s(measures=[REV_PLAN_PCT], perimeter=mention("m2"))))
    r = turn(eng, r, "¿Y comparado con Top Client?")
    r = turn(eng, r, "¿Quién cumple mejor?")
    assert r.meta["path"] == "recognizer" and "Va mejor Top Client" in r.answer_md  # +11,11 % against -14,55 %
    r = turn(eng, r, "¿Y quién va peor?")
    assert "Va peor Mid Market" in r.answer_md


def test_k41_3_clients_under_a_value_are_left_out_by_the_engine(tools):
    eng = make_engine(data_access(tools))
    r1 = ask(eng, "CCI% de LS", q1(s(measures=[{"key": "CCI%"}], perimeter=mention("m2"))))
    base = r1.answer_md.split("\n")[0]
    r = turn(eng, r1, "¿Y quitando los clientes de menos de 100 k$ de revenue?")
    assert r.meta["path"] == "recognizer" and "CCI%" in r.answer_md
    assert base.split(":")[1].strip() == r.answer_md.split("\n")[0].split(":")[1].strip()  # both clients (400 k$) stay
    assert "100 k$" in r.answer_md  # the assumption says what was left out
    r = ask(eng, "¿Y quitando los clientes de menos de 500 k$ de revenue?", state=r1.meta["state_json"])
    assert r.meta["outcome"] == "honest_no"  # both are under 500 k$: nothing left, said as such


def test_k41_3_a_threshold_in_the_other_currency_is_not_converted_or_answered_by_the_recogniser(tools):
    eng = make_engine(data_access(tools))
    r1 = ask(eng, "CCI% de LS", q1(s(measures=[{"key": "CCI%"}], perimeter=mention("m2"))))
    with pytest.raises(ReplayMiss):  # the recogniser declines (QV-07: no k€ against a k$ measure): the translator decides
        ask(eng, "¿Y quitando los clientes de menos de 100 k€ de revenue?", state=r1.meta["state_json"])
