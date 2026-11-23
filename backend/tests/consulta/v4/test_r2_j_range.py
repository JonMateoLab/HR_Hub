"""Decisión del controller 2026-11-04 (ISSUE-088): «por debajo del plan en menos de X» (and «menos de X por debajo», «a menos de X del
plan») is a RANGE on the deviation vs plan: -X < deviation < 0, in the measure's unit; «por encima del plan en menos de X» is
0 < deviation < X. The answer says the range. ISSUE-084's single-sided readings stay (bare «peor de 100k» = < -100 k$).

Synthetic close of test_r2_i_thresholds: Sub-CG LS, clients Revenue / plan: BIG-LOSS 40 / 200 (-160), SMALL-LOSS 90 / 150 (-60),
BIG-GAIN 300 / 50 (+250), PLAN-ONLY (no revenue) / 120 (-120)."""

from __future__ import annotations

import pytest

from app.agents.consulta.v2.adapter import EngineDataAccess
from app.agents.consulta.v4.cache.store import CacheStore, MemoryBackend
from app.agents.consulta.v4.ingress.normalize import normalize
from app.agents.consulta.v4.pipeline import V3Engine
from app.agents.consulta.v4.resolve.mentions import _mark_claims, resolve
from app.agents.consulta.v4.resolve.signature import delexicalise, state_shape
from app.agents.consulta.v4.resolve.thresholds import read_thresholds
from app.agents.consulta.v4.translate.backends import ReplayTranslator, replay_key
from tests.consulta.v4.e2e_support import CLIENT, REV, REV_PLAN_ABS, ask, mention, q1, s
from tests.consulta.v4.test_r2_i_thresholds import BIG_GAIN, BIG_LOSS, OK, PLAN_ONLY, SMALL_LOSS, _tools

DEV = REV_PLAN_ABS


@pytest.fixture()
def eng(tmp_path):
    return V3Engine(EngineDataAccess(_tools(tmp_path)), ReplayTranslator(None), CacheStore(MemoryBackend()), None)


def _reads(text):
    return [(r.cmp, r.value, r.unit, r.deviation, r.other) for r in read_thresholds(normalize(text))]


BELOW = [(">", -100.0, "k$", True, ("<", 0.0))]
ABOVE = [("<", 50.0, "k$", True, (">", 0.0))]


@pytest.mark.parametrize(
    "text, want",
    [
        ("clientes por debajo del plan en menos de 100k", BELOW),
        ("clientes por debajo del plan por menos de 100 k$", BELOW),
        ("clientes con menos de 100k por debajo del plan", BELOW),
        ("clientes a menos de 100k del plan", BELOW),
        ("clientes por encima del plan en menos de 50k", ABOVE),
        ("clientes con menos de 50k por encima del plan", ABOVE),
        # ISSUE-084 stays
        ("clientes por debajo del plan en más de 100k", [("<", -100.0, "k$", True, None)]),
        ("clientes con más de 100k por debajo del plan", [("<", -100.0, "k$", True, None)]),
        ("clientes con Sales peor de 100k", [("<", -100.0, "k$", True, None)]),
        ("clientes de menos de 100 k$", [("<", 100.0, "k$", False, None)]),
    ],
)
def test_a_range_phrase_maps_to_a_two_sided_condition(text, want):
    assert _reads(text) == want


def test_the_number_of_a_range_is_a_threshold_signed_by_the_phrase():
    nq = normalize("clientes por debajo del plan en menos de 100k")
    (n,) = _mark_claims(nq, nq.numbers)
    assert not n.claim and n.value == -100.0


# ---------------------------------------------------------------- e2e
def _cmp(op, measure=DEV, threshold=None):
    return {"op": "cmp", "measure": measure, "cmp": op, "threshold": threshold or {"number": "n1"}}


def _count(cond):
    return q1(s("conteo", measures=[DEV], population={"kind": "dim", "name": CLIENT}, perimeter=mention("m2"), condition=cond))


def _range(lo_op, hi_op, hi=None):
    return _count({"op": "and", "args": [_cmp(lo_op), _cmp(hi_op, threshold={"value": 0})]})


Q_BELOW = "¿cuántos clientes de Life Sciences están por debajo del plan en menos de 100k?"
Q_ABOVE = "¿cuántos clientes de Life Sciences están por encima del plan en menos de 300k?"


def test_below_the_plan_by_less_than_x_counts_the_clients_between_minus_x_and_zero(eng):
    r = ask(eng, Q_BELOW, _range(">", "<"))
    assert r.meta["outcome"] in OK, r.answer_md
    assert "entre −100,00 k$ y 0,00 k$" in r.answer_md, r.answer_md
    assert SMALL_LOSS in r.answer_md and BIG_LOSS not in r.answer_md and PLAN_ONLY not in r.answer_md, r.answer_md
    assert r.meta["verifier"]["checks"]["VC-03"] == "pass"


def test_a_one_sided_plan_is_conformed_to_the_range_without_a_second_translation(eng):
    n = len(eng.translator.calls)
    r = ask(eng, Q_BELOW, _count(_cmp("<")))  # what the translator got wrong: the «más de» reading
    assert r.meta["outcome"] in OK, r.answer_md
    assert "entre −100,00 k$ y 0,00 k$" in r.answer_md and SMALL_LOSS in r.answer_md and BIG_LOSS not in r.answer_md, r.answer_md
    assert len(eng.translator.calls) == n + 1, "conformed, not re-translated"


def test_above_the_plan_by_less_than_x_is_between_zero_and_x(eng):
    r = ask(eng, Q_ABOVE, _range("<", ">"))
    assert r.meta["outcome"] in OK, r.answer_md
    assert "entre 0,00 k$ y 300,00 k$" in r.answer_md, r.answer_md
    assert BIG_GAIN in r.answer_md and SMALL_LOSS not in r.answer_md, r.answer_md


def _one_sided_plus_other_measure():  # the engine cannot conform two measures: the missing side is VC-03's
    return _count({"op": "and", "args": [_cmp(">"), _cmp(">", measure=REV, threshold={"value": 0})]})


def test_a_plan_with_only_one_side_of_the_range_is_rejected_and_retranslated_once(eng):
    lex = eng.lexicon()
    d = delexicalise(resolve(normalize(Q_BELOW, lex), lex), state_shape(None, ()))
    eng.translator.record(replay_key(d.delex, d.signature + "|retry"), _range(">", "<"))
    n = len(eng.translator.calls)
    r = ask(eng, Q_BELOW, _one_sided_plus_other_measure())
    assert len(eng.translator.calls) == n + 2, "rejected by VC-03 and re-translated once"
    assert r.meta["outcome"] in OK and "entre −100,00 k$ y 0,00 k$" in r.answer_md, r.answer_md


def test_a_one_sided_plan_that_stays_so_is_never_a_verified_answer(eng):
    lex = eng.lexicon()
    d = delexicalise(resolve(normalize(Q_BELOW, lex), lex), state_shape(None, ()))
    eng.translator.record(replay_key(d.delex, d.signature + "|retry"), _one_sided_plus_other_measure())
    r = ask(eng, Q_BELOW, _one_sided_plus_other_measure())
    assert r.meta["outcome"] not in OK and not r.verified, r.answer_md
