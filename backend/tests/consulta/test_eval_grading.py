"""Eval harness unit tests (no CLI): grading with components, summary metrics, promotion rule.

TRACE: 06-EVALUATION §2-3; ADR-0025
"""

from __future__ import annotations

from types import SimpleNamespace

from evals.consulta.compare import promotion
from evals.consulta.golden import Case, _p95, grade, summarize


def res(md, comps=(), verified=True):
    return SimpleNamespace(answer_md=md, components=list(comps), verified=verified, error=None, meta={})


def test_grade_requires_the_component_kind():
    case = Case(11, "q", ["−5.372,28 k$"], ["k$"], component="waterfall")
    assert grade(case, res("Desviación −5.372,28 k$", [{"type": "chart", "kind": "waterfall"}]))["pass"]
    assert not grade(case, res("Desviación −5.372,28 k$"))["pass"]


def test_sin_dato_counts_as_no_source_but_figures_do_not():
    case = Case(16, "q", [], [], no_source=True)
    assert grade(case, res("Sin dato para ese periodo (solo está cargado Sep FY27, Q1)."))["pass"]
    assert not grade(case, res("Sin dato, pero Revenue fue 10,5 k$"))["pass"]


def test_summary_and_p95():
    rs = [
        {
            "pass": True,
            "unit_ok": True,
            "verified": True,
            "latency_s": s,
            "cost_usd": 0.1,
            "llm_calls": 2,
            "requests": 1,
        }
        for s in (10, 20, 30, 40)
    ]
    s = summarize(rs)
    assert (
        s["score"] == "4/4"
        and s["llm_calls"] == 8
        and s["latency_p50_s"] == 25
        and s["cost_usd_total"] == 0.4
    )
    assert _p95([1, 2, 3, 100]) == 100


def test_promotion_rule():
    v1 = {"orig": {"score": "8/10"}, "unverified_in_accepted": 0}
    ok = {"orig": {"score": "9/10"}, "new": {"score": "8/9"}, "unverified_in_accepted": 0}
    assert promotion(v1, ok)["promote"] is True
    assert promotion(v1, {**ok, "orig": {"score": "7/10"}})["promote"] is False
    assert promotion(v1, {**ok, "new": {"score": "7/9"}})["promote"] is False
    assert promotion(v1, {**ok, "unverified_in_accepted": 1})["promote"] is False
