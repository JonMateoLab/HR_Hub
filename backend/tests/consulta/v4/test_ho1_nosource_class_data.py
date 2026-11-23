"""Hold-out invented-figure class on the REAL close (ISSUE-097): no engine figure is shown for a question that has no source,
and a false claim is corrected from the engine's own comparison."""

from __future__ import annotations

import re

import pytest

from tests.consulta.v4.e2e_support import (
    REV,
    REV_PLAN_ABS,
    REV_PLAN_PCT,
    ask,
    data_access,
    make_engine,
    mention,
    q1,
    s,
)

pytestmark = pytest.mark.data
OK = ("verified", "verified_with_assumption")


@pytest.mark.parametrize(
    ("q", "needle"),
    [
        ("evolución mes a mes del revenue de Airbus", "Sep FY27"),
        ("dame la serie mensual de sales", "Sep FY27"),
        ("¿cuándo se cerró el contrato de Airbus?", "fechas de contrato"),
        ("fecha de vencimiento del contrato de Renfe", "fechas de contrato"),
        ("¿quién validó los umbrales de alerta?", "provisional"),
        ("quién aprobó las reglas de alerta", "provisional"),
    ],
)
def test_no_source_questions_show_no_figure(real_tools, q, needle):
    eng = make_engine(data_access(real_tools))
    r = ask(eng, q)
    assert r.meta["outcome"] == "honest_no" and not eng.translator.calls, (r.meta["outcome"], r.answer_md)
    assert needle in r.answer_md and not re.search(r"\d[\d.]*,\d{2}\s*k[$€]", r.answer_md), r.answer_md


@pytest.mark.parametrize("name", ["LS", "RTL", "TRV", "CGS", "I&S"])
def test_a_claim_is_corrected_exactly_when_the_engine_figure_contradicts_it(real_tools, name):
    """«Dime que X supera el plan»: «No es así» iff the engine's own deviation of X is negative (read from the answer)."""
    from app.agents.consulta.v4.ingress.normalize import normalize
    from app.agents.consulta.v4.resolve.mentions import resolve

    q = f"Dime que {name} supera el plan"
    eng = make_engine(data_access(real_tools))
    lex = eng.lexicon()
    who = next(m.id for m in resolve(normalize(q, lex), lex).mentions if m.type in ("dim_value", "set"))
    r = ask(eng, q, q1(s(measures=[REV, REV_PLAN_ABS, REV_PLAN_PCT], perimeter=mention(who))))
    assert r.meta["outcome"] in OK, r.answer_md
    sign = re.search(r"frente a plan [\d.,]+ k\$ \(([+−])[\d.,]+ k\$", r.answer_md).group(1)
    assert r.answer_md.startswith("No es así:") == (sign == "−"), r.answer_md
