"""Bank AD-11 (ISSUE-164, flip pass->fail by translator variance): «Dame el B/(W) Plan de Revenue en Operations» came back from the translator as
the LEVEL «Revenue» in the Operations variant with no comparison; QV-02 («operations solo existe para B/(W) Plan») rejected it twice in a row
and the answer was the fallback «no he podido convertirla». That level has no other meaning than the Operations deviation: it is re-written as
the deviation against the plan (absolute, the only form the Operations column has) before validation, on every translator path.
Synthetic close: Revenue Operations B/(W) Plan = -392 k$."""

from __future__ import annotations

import json

import pytest

from app.agents.consulta.v4.qpl import load_catalog, validate
from app.agents.consulta.v4.qpl.shape import operations_shape
from app.agents.consulta.v4.translate.backends import Translator
from tests.consulta.v4.e2e_support import REV, ask, data_access, make_engine, q1, s

CAT = load_catalog()
OK = ("verified", "verified_with_assumption")
OPS_LEVEL = {"key": "Revenue", "variant": "operations"}


@pytest.mark.parametrize(
    "q",
    ["Dame el B/(W) Plan de Revenue en Operations", "desviación de Revenue frente a plan, Operations", "¿Cuál es el B/(W) Plan Operations de Revenue?"],
)
def test_an_operations_level_is_answered_as_the_operations_deviation(tools, q):
    eng = make_engine(data_access(tools))
    r = ask(eng, q, q1(s(measures=[OPS_LEVEL])))
    assert r.meta["outcome"] in OK, r.answer_md
    assert "Operations" in r.answer_md and "−392,00 k$" in r.answer_md, r.answer_md


@pytest.mark.parametrize("key", ["Revenue", "Sales"])
def test_the_shape_is_fixed_on_the_translator_path_before_validation(key):
    text = json.dumps({"type": "query", "steps": [{"id": "s1", "output": "valor", "measures": [{"key": key, "variant": "operations"}]}]})
    res = Translator._findings(text, lambda p: validate(p, CAT))
    assert not isinstance(res, list), res
    m = res.plan.steps[0].measures[0]
    assert m.vs is not None and (m.vs.base, m.vs.form) == ("plan", "abs") and m.variant == "operations"


def test_a_comparison_already_there_or_a_measure_without_operations_is_left_to_qv02():
    keep = {"type": "query", "steps": [{"id": "s1", "output": "valor", "measures": [{"key": "Revenue", "variant": "operations", "vs": {"base": "plan", "form": "pct"}}]}]}
    from app.agents.consulta.v4.qpl.schema import parse_turn_plan

    assert operations_shape(parse_turn_plan(keep)) == parse_turn_plan(keep)
    other = {"type": "query", "steps": [{"id": "s1", "output": "valor", "measures": [{"key": "B2B", "variant": "operations"}]}]}
    assert operations_shape(parse_turn_plan(other)) == parse_turn_plan(other)
    assert {e.code for e in validate(operations_shape(parse_turn_plan(other)), CAT)} == {"QV-02"}


def test_a_plain_level_has_no_operations_rewrite(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "Revenue", q1(s(measures=[REV])))
    assert "Operations" not in r.answer_md and "vs" not in r.answer_md.split("\n")[0], r.answer_md
