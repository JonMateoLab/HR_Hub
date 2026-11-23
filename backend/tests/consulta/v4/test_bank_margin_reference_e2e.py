"""Decision of the controller (2026-11-05, golden G21): an answer against the plan or last year ALWAYS shows the reference value, a margin in pp
included: «CCI% de …: 23,83 % frente a plan 27,64 % (−3,81 pp)». ISSUE-158: b53b35e left margins out («a margin in pp has no value
to show») and the golden turn «¿cómo está el margen (CCI%) frente al plan y frente al año pasado?» stayed WRONG-VERIFIED (the plan CCI%
and the last-year CCI% were nowhere). The plan margin is the engine's own `CCI% Plan` (Contract CI Plan / Revenue Plan), the last-year one `CCI% LFY`."""

from __future__ import annotations

import re

import pytest

from tests.consulta.v4.e2e_support import VS, ask, data_access, make_engine, q1, s

OK = ("verified", "verified_with_assumption")
CCI = {"key": "CCI%"}
PLAN_PP = {"key": "CCI%", "vs": VS("plan", "pp")}
LFY_PP = {"key": "CCI%", "vs": VS("lfy", "pp")}


def _pct(text: str, pat: str) -> float:
    m = re.search(pat, text)
    assert m, text
    return float(m.group(1).replace(".", "").replace(",", "."))


@pytest.mark.parametrize(
    "q",
    [
        "¿Cómo está el margen (CCI%) frente al plan y frente al año pasado?",
        "CCI% contra el plan y contra el año pasado",
        "margen vs plan y vs año pasado",
    ],
)
def test_a_margin_against_plan_and_last_year_shows_both_reference_values(tools, q):
    eng = make_engine(data_access(tools))
    r = ask(eng, q, q1(s(measures=[CCI, PLAN_PP, LFY_PP])))
    assert r.meta["outcome"] in OK, r.answer_md
    actual = _pct(r.answer_md, r"CCI% de [^:]*: (\d+,\d\d) %")
    plan = _pct(r.answer_md, r"frente a plan (\d+,\d\d) %")
    ly = _pct(r.answer_md, r"frente al año pasado (\d+,\d\d) %")
    assert plan == pytest.approx(actual + 3.81, abs=0.02), r.answer_md
    assert ly == pytest.approx(actual - 2.65, abs=0.02), r.answer_md
    assert "−3,81 pp" in r.answer_md and "+2,65 pp" in r.answer_md, r.answer_md


def test_a_margin_against_plan_alone_shows_the_plan_margin(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "CCI% vs plan", q1(s(measures=[CCI, PLAN_PP])))
    assert r.meta["outcome"] in OK, r.answer_md
    assert re.search(r"frente a plan \d+,\d\d % \(−3,81 pp\)", r.answer_md), r.answer_md
    assert "año pasado" not in r.answer_md, r.answer_md


def test_a_plain_margin_has_no_reference(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "CCI%", q1(s(measures=[CCI])))
    assert "frente a plan" not in r.answer_md and "año pasado" not in r.answer_md, r.answer_md
