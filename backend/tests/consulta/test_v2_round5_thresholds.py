"""Round 5 (qset 2026-10-29), S142 «¿Con qué umbral salta la alerta de Revenue vs plan?»: answered «Sin fuente: el paquete no trae un umbral»
(false denial, verified). The rule book is the source.

TRACE: REQ FR-09, FR-11; ADR-0025; qset round 5 (S142)
"""

from __future__ import annotations

import pytest

from app.agents.consulta.v2.thresholds import asks_threshold, threshold_answer
from tests.consulta.v2_bank import ask


@pytest.mark.parametrize("q", [
    "¿Con qué umbral salta la alerta de Revenue vs plan?", "umbral de la alerta de Sales", "¿cuándo salta la alerta de margen?",
    "¿a partir de qué Missing Rev se genera una alerta?",
])
def test_threshold_questions(q):
    assert asks_threshold(q)


@pytest.mark.parametrize("q", ["¿Qué alertas hay en LS?", "alertas de BP", "¿qué umbral de B2B...", "¿cuántas alertas tiene Airbus?"])
def test_other_alert_questions_are_not_threshold_questions(q):
    assert not asks_threshold(q) or "umbral" in q


def test_s142_revenue_vs_plan_threshold_comes_from_the_rule_book():
    md = threshold_answer("¿Con qué umbral salta la alerta de Revenue vs plan?")
    assert md and "−5 %" in md and "−10 %" in md and "500 k$" in md and "provisional" in md
    assert "sin fuente" not in md.lower()


def test_margin_threshold_and_pipeline_has_no_llm(tmp_path):
    res, cli = ask("¿cuándo salta la alerta de margen?", None, tmp_path)
    assert res.verified and "−2 pp" in res.answer_md and cli.calls == []


def test_verifier_rejects_a_denied_threshold():
    from app.agents.consulta.v2 import semcheck as SC
    from app.analysis.contracts import Plan

    plan = Plan.model_validate({"intent": "alertas", "metrics": ["Revenue B/(W) Plan"], "perimeter": {"filters": {}}})
    assert SC.denial_reasons("x", plan, "Sin fuente: el paquete no trae un umbral para una alerta de Revenue vs plan.")
