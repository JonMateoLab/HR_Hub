"""Decisión del controller 2026-11-04 (synthetic users P1, B1): «¿y por qué?» / «¿de dónde viene el gap?» after a TOTAL explains the
deviation by Sub-CG (the default axis), small accounts and not-assigned as their own lines. After the four-KPI headline it
explains Revenue unless another KPI is named, and says which. Never a 503 with internal jargon: what cannot be explained is a
plain answer with suggestions."""

from __future__ import annotations

import pytest

from tests.consulta.v4.e2e_support import REV, REV_PLAN_ABS, ask, data_access, make_engine, mention, q1, s

OK = ("verified", "verified_with_assumption")
JARGON = ("puente:", "eje de agrupación", "en abs", "NotImplemented", "Consulta no disponible")


def _total(eng):
    return ask(eng, "Revenue contra plan de todo SPP", q1(s(measures=[REV, REV_PLAN_ABS], perimeter=mention("m3"))))


@pytest.mark.parametrize("q", ["¿y por qué?", "¿por qué?", "¿de dónde viene el gap?", "¿de dónde viene la desviación?"])
def test_why_after_a_total_is_the_bridge_by_sub_cg(tools, q):
    eng = make_engine(data_access(tools))
    r = _total(eng)
    n = len(eng.translator.calls)
    w = ask(eng, q, state=r.meta["state_json"])
    assert not w.error and w.meta["outcome"] in OK and w.meta["path"] == "recognizer", (w.error, w.answer_md)
    assert len(eng.translator.calls) == n, "the LLM was called"
    assert "Sub-CG" in w.answer_md, w.answer_md  # the axis is said
    assert not any(j in w.answer_md for j in JARGON), w.answer_md
    plan = w.meta["plan_json"]["plan"] if "plan" in w.meta["plan_json"] else w.meta["plan_json"]
    assert "puente" in str(plan) and "Sub-CG" in str(plan)


def test_why_after_the_headline_explains_revenue_and_says_so(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "¿cómo vamos?")
    n = len(eng.translator.calls)
    w = ask(eng, "¿y por qué?", state=r.meta["state_json"])
    assert not w.error and w.meta["outcome"] in OK and w.meta["path"] == "recognizer", (w.error, w.answer_md)
    assert len(eng.translator.calls) == n
    assert "Explico Revenue" in w.answer_md and "Sub-CG" in w.answer_md, w.answer_md
    assert not any(j in w.answer_md for j in JARGON), w.answer_md


def test_why_after_the_headline_with_a_named_kpi_explains_that_kpi(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "¿cómo vamos?")
    w = ask(eng, "¿y por qué Sales?", state=r.meta["state_json"])
    assert not w.error and w.meta["outcome"] in OK, (w.error, w.answer_md)
    assert "Sales" in w.answer_md and "Explico Revenue" not in w.answer_md, w.answer_md


@pytest.mark.parametrize("kpi", ["el CCI%", "Missing Rev"])
def test_a_kpi_that_has_no_bridge_is_a_plain_answer_with_suggestions(tools, kpi):
    eng = make_engine(data_access(tools))
    r = ask(eng, "¿cómo vamos?")
    w = ask(eng, f"¿y por qué {kpi}?", state=r.meta["state_json"])
    assert not w.error and w.meta["outcome"] != "unavailable", (w.error, w.answer_md)
    assert not any(j in w.answer_md for j in JARGON), w.answer_md
    assert w.meta.get("clarify_options"), w.meta


def test_a_bridge_the_engine_cannot_build_is_a_plain_answer_not_a_503(tools, monkeypatch):
    from app.agents.consulta.v4 import outputs
    from app.agents.consulta.v4.outputs.base import NotImplementedOutput

    def refuse(res, ctx):
        raise NotImplementedOutput("puente: solo importes en k$ frente a plan en abs, con un eje de agrupación")

    monkeypatch.setitem(outputs.BUILDERS, "puente", refuse)  # what the engine said to the user as a 503 (P1, B1)
    eng = make_engine(data_access(tools))
    w = ask(eng, "Puente de Revenue frente a plan de todo SPP", q1(s("puente", measures=[REV_PLAN_ABS], perimeter=mention("m4"))))
    assert not w.error and w.meta["outcome"] != "unavailable", (w.error, w.answer_md)
    assert not any(j in w.answer_md for j in JARGON), w.answer_md
    assert w.meta.get("clarify_options") and "Sub-CG" in w.answer_md, w.answer_md
