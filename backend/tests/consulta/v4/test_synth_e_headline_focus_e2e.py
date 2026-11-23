"""Qset2 C06 (decisión del controller 2026-11-04, synthetic users E): the four-KPI headline leaves a DATA focus (the perimeter it
showed and its Revenue), so the follow-ups that refer back bind to it: «¿qué clientes la explican?» = the drivers of the
Revenue deviation by client inside the headline's perimeter, «¿y missing rev?» = Missing Rev of the same perimeter, and none of
them falls to the generic «¿Qué quieres ver?» menu or loses the block. A KPI the question names wins over Revenue."""

from __future__ import annotations

import pytest

from tests.consulta.v4.e2e_support import ask, data_access, make_engine

OK = ("verified", "verified_with_assumption")


def _headline(eng, q="¿cómo va el bloque NS?"):
    r = ask(eng, q)
    assert r.meta["outcome"] in OK and "Missing Rev:" in r.answer_md, r.answer_md
    return r


def _plan_str(r):
    return str(r.meta["plan_json"])


def test_the_headline_leaves_a_data_focus_on_its_perimeter_and_keeps_the_meta_aside(tools):
    eng = make_engine(data_access(tools))
    st = _headline(eng).meta["state_json"]
    assert st["focus"] is not None and st["focus"]["kind"] == "data", st
    fs = st["focus"]["query"]["steps"][0]
    assert fs["perimeter"] == st["meta_focus"]["query"]["steps"][0]["perimeter"], (fs, st["meta_focus"])
    assert st["meta_focus"]["query"]["steps"][0]["meta"]["source"] == "headline"


@pytest.mark.parametrize("q", ["¿qué clientes la explican?", "que clientes la explican", "¿cuáles son los clientes que la explican?"])
def test_who_explains_it_is_the_revenue_deviation_by_client_in_the_perimeter(tools, q):
    eng = make_engine(data_access(tools))
    r = _headline(eng)
    n = len(eng.translator.calls)
    w = ask(eng, q, state=r.meta["state_json"])
    assert not w.error and w.meta["outcome"] in OK and w.meta["path"] == "recognizer", (w.error, w.answer_md)
    assert len(eng.translator.calls) == n, "the LLM was called"
    assert "¿Qué quieres ver?" not in w.answer_md, w.answer_md
    assert "Explico la desviación de Revenue" in w.answer_md, w.answer_md
    p = _plan_str(w)
    assert "drivers" in p and "NS" in p, p


def test_who_explains_the_named_kpi_uses_that_kpi(tools):
    eng = make_engine(data_access(tools))
    r = _headline(eng)
    w = ask(eng, "¿qué clientes explican Sales?", state=r.meta["state_json"])
    assert not w.error and w.meta["outcome"] in OK, (w.error, w.answer_md)
    assert "Explico la desviación de Sales" in w.answer_md and "Revenue" not in w.answer_md.split("\n")[0], w.answer_md
    assert "NS" in _plan_str(w)


@pytest.mark.parametrize("q", ["¿y missing rev?", "y el Sales?"])
def test_a_metric_swap_after_the_headline_keeps_the_perimeter(tools, q):
    eng = make_engine(data_access(tools))
    r = _headline(eng)
    w = ask(eng, q, state=r.meta["state_json"])
    assert not w.error and w.meta["outcome"] in OK, (w.error, w.answer_md)
    assert "NS" in w.answer_md.splitlines()[0] + w.answer_md.splitlines()[-1], w.answer_md


def test_a_metric_swap_after_the_drivers_keeps_the_perimeter(tools):
    eng = make_engine(data_access(tools))
    r = _headline(eng)
    d = ask(eng, "¿qué clientes la explican?", state=r.meta["state_json"])
    w = ask(eng, "¿y missing rev?", state=d.meta["state_json"])
    assert not w.error and w.meta["outcome"] in OK, (w.error, w.answer_md)
    assert "NS" in w.answer_md, w.answer_md


def test_why_after_the_headline_still_explains_revenue_by_sub_cg(tools):
    eng = make_engine(data_access(tools))
    r = _headline(eng)
    w = ask(eng, "¿y por qué?", state=r.meta["state_json"])
    assert "Explico Revenue" in w.answer_md and "Sub-CG" in w.answer_md, w.answer_md
