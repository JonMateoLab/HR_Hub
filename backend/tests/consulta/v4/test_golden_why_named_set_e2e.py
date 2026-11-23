"""Golden G35 (root cause): «¿por qué?» after a figure for a NAMED SET that is one group («Top Client» = the Sub-CG of that name)
explained the variation by Sub-CG, the default axis: one bar, «concentra 100 %» and a «resto» of 0,00 (a tautology). A named set that
pins one value of one dimension is ONE group, so «¿por qué?» explains its drivers, like any other single group."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.ingress.normalize import normalize
from app.agents.consulta.v4.resolve.mentions import resolve
from tests.consulta.v4.e2e_support import REV_PLAN_ABS, ask, data_access, make_engine, mention, q1, s

OK = ("verified", "verified_with_assumption")


def _first(eng, question, mid):
    return ask(eng, question, q1(s(measures=[REV_PLAN_ABS], perimeter=mention(mid))))


def _why(eng, prev, text="¿por qué?"):
    n = len(eng.translator.calls)
    r = ask(eng, text, state=prev.meta["state_json"])
    assert len(eng.translator.calls) == n, (text, r.answer_md)
    return r


@pytest.mark.parametrize(
    "question",
    [
        "¿Cómo va Top Client frente al plan?",
        "Revenue de Top Client contra el plan",
        "Top Client vs plan en Revenue",
    ],
)
def test_why_of_a_named_set_is_its_drivers_not_a_one_bar_bridge(tools, question):
    eng = make_engine(data_access(tools))
    lex = eng.lexicon()
    table = resolve(normalize(question, lex), lex)
    mid = next(m.id for m in table.mentions if m.type == "set")
    r = _first(eng, question, mid)
    assert r.meta["outcome"] in OK, r.answer_md
    r = _why(eng, r)
    assert r.meta["outcome"] in OK, r.answer_md
    assert r.meta["path"] == "recognizer", r.meta
    assert "concentra 100" not in r.answer_md, r.answer_md
    assert "eje por defecto" not in r.answer_md, r.answer_md
    assert "volumen" in r.answer_md.lower() and "margen" in r.answer_md.lower(), r.answer_md


def test_why_of_the_whole_close_still_bridges_by_the_default_axis(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "Revenue vs plan", q1(s(measures=[REV_PLAN_ABS])))
    r = _why(eng, r)
    assert "Sub-CG" in r.answer_md and "eje por defecto" in r.answer_md, r.answer_md
