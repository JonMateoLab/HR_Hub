"""Decisión del controller 2026-11-04 (qset2 S214): a «why» whose question states a universal claim about the groups it covers
(«todos … por debajo del plan», «ninguno … por encima del plan») corrects a FALSE premise first, from engine figures, then
shows the drivers. A true premise adds nothing. Synthetic close: Top Client and I&S are above plan, LS and «0» below."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.outputs.drivers import premise_claim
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

OK = ("verified", "verified_with_assumption")
SUBCG = [{"kind": "dim", "name": "Sub-CG"}]


@pytest.mark.parametrize(
    "text,expected",
    [
        ("por que todos los sub-cg estan por debajo de plan?", ("all", "below")),
        ("¿Por qué todas las cuentas van por encima del plan?", ("all", "above")),
        ("por que ninguno esta por encima del plan", ("none", "above")),
        ("por que ningun bloque esta por debajo de plan", ("none", "below")),
        ("por que estan por debajo de plan?", None),
        ("por que no todos estan por debajo de plan?", None),
        ("por que todos los clientes tienen revenue?", None),
    ],
)
def test_the_universal_claim_is_read_from_the_words(text, expected):
    assert premise_claim(text) == expected


def _why(tools, text, perimeter=None):
    eng = make_engine(data_access(tools))
    plan = q1(s("drivers", measures=[REV, REV_PLAN_ABS, REV_PLAN_PCT], group_by=SUBCG, **({"perimeter": perimeter} if perimeter else {})))
    return ask(eng, text, plan)


def test_a_false_all_below_premise_is_corrected_first_with_the_engine_figure(tools):
    r = _why(tools, "por que todos los sub-cg estan por debajo de plan?")
    assert r.meta["outcome"] in OK, r.answer_md
    first = r.answer_md.split("\n\n")[0]
    assert first.startswith("No todos: Top Client va por encima del plan (+100,00 k$) y 1 más."), first
    assert "se explica por:" in first, first
    assert "volumen:" in r.answer_md


def test_a_true_premise_adds_nothing(tools):
    r = _why(tools, "por que ls tiene todos sus sub-cg por debajo de plan?", perimeter=mention("m2"))
    assert r.meta["outcome"] in OK, r.answer_md
    assert "No todos" not in r.answer_md and r.answer_md.startswith("La desviación de"), r.answer_md


def test_a_false_none_above_premise_is_corrected(tools):
    r = _why(tools, "por que ningun sub-cg esta por encima de plan?")
    assert r.meta["outcome"] in OK, r.answer_md
    assert r.answer_md.startswith("No es así: Top Client va por encima del plan (+100,00 k$) y 1 más."), r.answer_md


def test_no_claim_no_correction(tools):
    r = _why(tools, "por que estan por debajo de plan los sub-cg?")
    assert r.meta["outcome"] in OK and r.answer_md.startswith("La desviación de"), r.answer_md


@pytest.mark.data
def test_data_s214_all_blocks_below_plan_names_the_block_above_first(real_tools):
    e = make_engine(data_access(real_tools))
    plan = q1(s("drivers", measures=[REV, REV_PLAN_ABS, REV_PLAN_PCT], perimeter=mention("m2")))
    r = ask(e, "por que todos los bloques de responsable estan por debajo de plan?", plan)
    assert r.meta["outcome"] in OK and r.verified, r.answer_md
    first = r.answer_md.split("\n\n")[0]
    assert first.startswith("No todos: ") and " va por encima del plan (+" in first and " k$)" in first, first
    assert "se explica por:" in first and "Los bloques que más pesan" in r.answer_md
