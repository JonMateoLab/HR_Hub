"""Hold-out stream 2, cause 4: «B/(W) Plan Operations» (vs the standard B/(W) Plan) is selectable and named.

Root cause: the portal completion of «una cifra frente a una base» (level + abs + %) copied the `operations` variant
onto a level and a % that have no Operations column, so the plan the translator wrote correctly could not compile.
Synthetic close: Revenue Operations B/(W) Plan = -392 k$."""

from __future__ import annotations

import pytest

from tests.consulta.v4.e2e_support import REV, VS, ask, data_access, make_engine, q1, s
from tests.consulta.v4.ho2_support import qv_codes

OK = ("verified", "verified_with_assumption")
OPS_ABS = {"key": "Revenue", "variant": "operations", "vs": VS("plan", "abs")}


@pytest.mark.parametrize(
    "q",
    ["Dame el B/(W) Plan de Revenue en Operations", "Revenue vs plan en la variante Operations", "desviación de Revenue frente a plan, Operations"],
)
def test_operations_deviation_is_answered_and_named(tools, q):
    eng = make_engine(data_access(tools))
    r = ask(eng, q, q1(s(measures=[OPS_ABS])))
    assert r.meta["outcome"] in OK, r.answer_md
    assert "Operations" in r.answer_md and "−392,00 k$" in r.answer_md, r.answer_md


def test_standard_or_operations_shows_both_variants_side_by_side(tools):
    eng = make_engine(data_access(tools))
    std = {"key": "Revenue", "vs": VS("plan", "abs")}
    r = ask(eng, "¿Revenue frente a plan: estándar u Operations?", q1(s(measures=[std, OPS_ABS])))
    assert r.meta["outcome"] in OK, r.answer_md
    assert "(Operations)" in r.answer_md and "−392,00 k$" in r.answer_md, r.answer_md
    assert r.answer_md.count("Revenue") >= 2


def test_one_key_spelling_of_the_operations_deviation_is_the_same_answer(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "Dame el B/(W) Plan de Revenue en Operations", q1(s(measures=[{"key": "Revenue B/(W) Plan", "variant": "operations"}])))
    assert r.meta["outcome"] in OK and "−392,00 k$" in r.answer_md, r.answer_md


def test_operations_has_no_percent_form_and_says_so(tools):
    """Asking for a form that has no Operations column stays an honest refusal, never a silently different figure."""
    eng = make_engine(data_access(tools))
    r = ask(eng, "Revenue vs plan en % en Operations", q1(s(measures=[{"key": "Revenue", "variant": "operations", "vs": VS("plan", "pct")}])))
    assert r.meta["outcome"] not in OK or "392" not in r.answer_md, r.answer_md


def test_operations_never_adds_a_level_for_other_measures(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "Revenue vs plan", q1(s(measures=[REV, {"key": "Revenue", "vs": VS("plan", "abs")}])))
    assert r.meta["outcome"] in OK and "Operations" not in r.answer_md, r.answer_md


def test_the_translator_prompt_names_the_operations_variant_and_its_one_shape(tools):
    from app.agents.consulta.v4.translate.prompt import build_system_prompt

    eng = make_engine(data_access(tools))
    text = build_system_prompt(eng.cat)
    assert 'variant:"operations"' in text and "estándar u Operations" in text


# ---- «B/(W) Plan» written as ONE key is «<metric> vs plan»: the metric and the base word are consumed (QV-05)
@pytest.mark.parametrize("q", ["Dame el B/(W) Plan de Revenue en Operations", "B/(W) Plan Operations de Sales", "desviación de Sales frente a plan en Operations"])
def test_bw_plan_key_consumes_metric_and_base(tools, q):
    key = "Sales B/(W) Plan" if "Sales" in q else "Revenue B/(W) Plan"
    assert qv_codes(tools, q, q1(s(measures=[{"key": key, "variant": "operations"}]))) == []


