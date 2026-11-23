"""Hold-out stream 2, cause 3: B2B is book to bill (Sales / Revenue), a NUMBER. A threshold on it is written bare («0,5»),
in x («1,2x») or in % («80 %» = 0,8) and is ANSWERED as the plain number («0,50») everywhere (controller 2026-11-16, ISSUE-181);
a k$ threshold is never applied to a ratio."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.ingress.normalize import normalize
from app.agents.consulta.v4.qpl.units import UnitError, to_engine
from tests.consulta.v4.e2e_support import CLIENT, ask, data_access, make_engine, q1, s
from tests.consulta.v4.ho2_support import qv_codes

OK = ("verified", "verified_with_assumption")
CL = {"kind": "dim", "name": CLIENT}


def cond(op: str = "<", measure: dict | None = None) -> dict:
    return {"op": "cmp", "measure": measure or {"key": "B2B"}, "cmp": op, "threshold": {"number": "n1"}}


def ranking(**kw):
    return q1(s("ranking", measures=[{"key": "B2B"}], group_by=[CL], condition=cond(), **kw))


# ---- units ------------------------------------------------------------------------------------------------------
def test_multiple_threshold_accepts_bare_x_and_percent():
    assert to_engine(0.5, None, "ratio", "multiple") == 0.5
    assert to_engine(1.2, "x", "ratio", "multiple") == 1.2
    assert to_engine(80, "%", "ratio", "multiple") == pytest.approx(0.8)


@pytest.mark.parametrize("read", ["k$", "k€", "M$", "pp", "months"])
def test_a_money_threshold_is_never_applied_to_a_ratio(read):
    with pytest.raises(UnitError) as e:
        to_engine(500, read, "ratio", "multiple")
    assert e.value.code in ("QV-07", "QV-09")


def test_x_does_not_fit_a_percentage_measure():
    with pytest.raises(UnitError):
        to_engine(1.2, "x", "ratio", "pct_ratio")


def test_deviation_of_a_multiple_is_in_x_not_percent():
    assert to_engine(0.2, "x", "ratio", "multiple_dev") == 0.2
    with pytest.raises(UnitError):
        to_engine(20, "%", "ratio", "multiple_dev")


@pytest.mark.parametrize("q,value", [("clientes con B2B de menos de 1,2x", 1.2), ("B2B menor de 2 x", 2.0), ("B2B >= 0,8x", 0.8)])
def test_the_reader_keeps_x_as_a_unit(tools, q, value):
    eng = make_engine(data_access(tools))
    nq = normalize(q, eng.lexicon())
    assert [(n.value, n.unit_hint) for n in nq.numbers] == [(value, "x")]


# ---- end to end -------------------------------------------------------------------------------------------------
@pytest.mark.parametrize(
    "q,shown",
    [
        ("Clientes con B2B menor de 0,5", "0,50"),
        ("¿Qué clientes tienen un B2B por debajo de 1?", "1,00"),
        ("clientes con B2B de menos de 1,2x", "1,20"),
        ("clientes con B2B menor del 80 %", "0,80"),
        ("clientes con B2B < 80%", "0,80"),
    ],
)
def test_b2b_threshold_is_answered_and_shown_in_x(tools, q, shown):
    eng = make_engine(data_access(tools))
    r = ask(eng, q, ranking())
    assert r.meta["outcome"] in OK, r.answer_md
    assert f"B2B < {shown}" in r.answer_md or f"B2B ≤ {shown}" in r.answer_md, r.answer_md
    text = r.answer_md.split("```")[0]
    assert f"{shown}x" not in text and f"{shown} %" not in text and "k$" not in text, r.answer_md


def test_a_k_dollar_threshold_on_b2b_is_refused_not_applied(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "clientes con B2B menor de 500 k$", ranking())
    assert r.meta["outcome"] not in OK, r.answer_md


def test_the_threshold_of_a_count_over_b2b_is_in_x(tools):
    eng = make_engine(data_access(tools))
    plan = q1(
        s(
            "conteo",
            measures=[{"key": "B2B"}],
            population={"kind": "dim", "name": CLIENT},
            condition=cond(),
        )
    )
    r = ask(eng, "¿Cuántos clientes tienen un B2B menor de 0,8x?", plan)
    assert r.meta["outcome"] in OK, r.answer_md
    assert "0,80" in r.answer_md and "0,80x" not in r.answer_md and "80,00 %" not in r.answer_md, r.answer_md


def _dev_plan():
    vs = {"key": "B2B", "vs": {"base": "plan", "form": "abs"}}
    return q1(s("ranking", measures=[vs], group_by=[CL], condition=cond("<", vs)))


@pytest.mark.parametrize("q", ["clientes con B2B por debajo del plan en más de 0,2x", "clientes con B2B 0,2 por debajo del plan"])
def test_b2b_deviation_threshold_in_x_or_bare_validates(tools, q):
    assert qv_codes(tools, q, _dev_plan()) == []


@pytest.mark.parametrize("q", ["clientes con B2B por debajo del plan en más de 20 %", "clientes con B2B por debajo del plan en más de 200 k$"])
def test_b2b_deviation_threshold_in_percent_or_money_is_refused(tools, q):
    assert [c for c, _p in qv_codes(tools, q, _dev_plan())] == ["QV-09"]
