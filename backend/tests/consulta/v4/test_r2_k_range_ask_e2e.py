"""Decisión del controller 2026-11-04 (ISSUE-090): «a menos de X del plan» has no direction, so it has two readings and the tool ASKS,
each option answered by the engine; phrases that say the direction keep the ISSUE-088 / ISSUE-084 reading.

Synthetic close of test_r2_j_range: Sub-CG LS, clients Revenue / plan: BIG-LOSS 40 / 200 (-160), SMALL-LOSS 90 / 150 (-60),
BIG-GAIN 300 / 50 (+250), PLAN-ONLY (no revenue) / 120 (-120)."""

from __future__ import annotations

import pytest

from app.agents.consulta.v2.adapter import EngineDataAccess
from app.agents.consulta.v4.cache.store import CacheStore, MemoryBackend
from app.agents.consulta.v4.ingress.normalize import normalize
from app.agents.consulta.v4.pipeline import V3Engine
from app.agents.consulta.v4.resolve.thresholds import read_thresholds
from app.agents.consulta.v4.translate.backends import ReplayTranslator
from tests.consulta.v4.e2e_support import ask
from tests.consulta.v4.test_r2_i_thresholds import BIG_GAIN, BIG_LOSS, OK, SMALL_LOSS, _tools
from tests.consulta.v4.test_r2_j_range import _cmp, _count, _range

Q_ASK = "¿cuántos clientes de Life Sciences están a menos de 100k del plan?"
QUESTION = "¿Por debajo del plan en menos de 100,00 k$, o a menos de 100,00 k$ del plan por encima o por debajo?"


@pytest.fixture()
def eng(tmp_path):
    return V3Engine(EngineDataAccess(_tools(tmp_path)), ReplayTranslator(None), CacheStore(MemoryBackend()), None)


def _follow(eng, prev, text):
    n = len(eng.translator.calls)
    r = ask(eng, text, state=prev.meta["state_json"])
    assert len(eng.translator.calls) == n, "the pick is read from the held options, no model call"
    return r


def _asked(eng):
    return ask(eng, Q_ASK, _count(_cmp("<")))


def test_a_menos_de_x_del_plan_asks_the_direction(eng):
    r = _asked(eng)
    assert r.meta["outcome"] == "clarify" and not r.verified, r.answer_md
    assert QUESTION in r.answer_md, r.answer_md
    assert [o["id"] for o in r.meta["clarify_options"]] == ["por_debajo", "ambos_lados"]
    assert SMALL_LOSS not in r.answer_md and BIG_GAIN not in r.answer_md


def test_pick_1_is_below_the_plan_only(eng):
    r = _follow(eng, _asked(eng), "La 1")
    assert r.meta["path"] == "pending" and r.meta["outcome"] in OK, r.answer_md
    assert "entre −100,00 k$ y 0,00 k$" in r.answer_md, r.answer_md
    assert SMALL_LOSS in r.answer_md and BIG_GAIN not in r.answer_md and BIG_LOSS not in r.answer_md, r.answer_md


def test_pick_2_is_both_sides_of_the_plan(eng):
    r = _follow(eng, _asked(eng), "La 2")
    assert r.meta["path"] == "pending" and r.meta["outcome"] in OK, r.answer_md
    assert "entre −100,00 k$ y 100,00 k$" in r.answer_md, r.answer_md
    assert SMALL_LOSS in r.answer_md and BIG_GAIN not in r.answer_md and BIG_LOSS not in r.answer_md, r.answer_md


def test_the_read_of_a_menos_de_x_del_plan_is_flagged_ambiguous():
    (r,) = read_thresholds(normalize("clientes a menos de 100k del plan"))
    assert r.ambiguous
    for text in ("clientes por debajo del plan en menos de 100k", "clientes con menos de 50k por encima del plan",
                 "clientes por debajo del plan en más de 100k", "clientes de menos de 100 k$"):
        assert not any(x.ambiguous for x in read_thresholds(normalize(text))), text


@pytest.mark.parametrize(
    "text, plan, phrase",
    [
        ("¿cuántos clientes de Life Sciences están por debajo del plan en menos de 100k?", _range(">", "<"), "entre −100,00 k$ y 0,00 k$"),
        ("¿cuántos clientes de Life Sciences están por encima del plan en menos de 300k?", _range("<", ">"), "entre 0,00 k$ y 300,00 k$"),
    ],
)
def test_phrases_with_a_direction_are_answered_without_asking(eng, text, plan, phrase):
    r = ask(eng, text, plan)
    assert r.meta["outcome"] in OK, r.answer_md
    assert phrase in r.answer_md, r.answer_md
