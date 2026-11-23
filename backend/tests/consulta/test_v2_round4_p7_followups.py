"""Round 4, P7 (qset 2026-10-28): follow-ups. «volviendo a lo de antes, ¿y el Sales?» returns to the perimeter of the last DATA
answer (M07.T3); «no, quería Sub-Ind» re-groups by Sub-Ind keeping metric, order and top-N (M10.T3).

TRACE: REQ FR-11 (TDS §7); ADR-0025; qset TRIAGE P7 (M07 M10)
"""

from __future__ import annotations

import pytest

from app.agents.consulta.v2.adapter import EngineDataAccess
from app.analysis.contracts import Plan
from tests.consulta.v2_bank import ask


@pytest.fixture(scope="module")
def access(real_tools):
    return EngineDataAccess(real_tools)


def _h(q, raw):
    return (q, "x", Plan.model_validate(raw).model_dump())


@pytest.mark.data
def test_m07_t3_back_to_the_topic_after_a_definition_keeps_the_perimeter_of_the_data_answer(access, tmp_path):
    hist = [
        _h("Revenue de LS", {"intent": "valor", "metrics": ["Revenue"], "perimeter": {"filters": {"Sub-CG": "LS"}}}),
        _h("por cierto, ¿qué es el GILC?", {"intent": "definicion", "metrics": ["Rev GILC%"]}),
    ]
    res, cli = ask("volviendo a lo de antes, ¿y el Sales?", access, tmp_path, None, hist)
    assert res.verified, res.meta["reasons"]
    assert res.meta["plan"]["perimeter"]["filters"] == {"Sub-CG": "LS"} and res.meta["plan"]["metrics"] == ["Sales"]
    assert cli.calls == [] or cli.calls == ["writer"]  # no planner call: the perimeter is the data answer's


@pytest.mark.data
def test_m07_t3_without_a_perimeter_is_the_total_sales(access, tmp_path):
    hist = [
        _h("Revenue total", {"intent": "valor", "metrics": ["Revenue"], "perimeter": {"filters": {}}}),
        _h("por cierto, ¿qué es el GILC?", {"intent": "definicion", "metrics": ["Rev GILC%"]}),
    ]
    res, _ = ask("volviendo a lo de antes, ¿y el Sales?", access, tmp_path, None, hist)
    assert res.verified, res.meta["reasons"]
    assert "31.116,94 k$" in res.answer_md and "GILC" not in res.answer_md


@pytest.mark.data
def test_m30_t1_the_cluster_named_after_a_mm_cluster_answer_is_the_plain_cluster(access, tmp_path):
    hist = [_h("CCI% del MM-cluster Transportation", {"intent": "valor", "metrics": ["CCI%"],
            "perimeter": {"filters": {"Segment": "MM-PRD", "MM-Cluster": "Transportation"}}})]  # fmt: skip
    plan = {"intent": "valor", "metrics": ["CCI%"], "perimeter": {"filters": {"MM-Cluster": "Transportation", "Segment": "MM-PRD"}},
            "follow_up_of": "CCI% del MM-cluster Transportation"}  # what Haiku planned: it kept Mid Market  # fmt: skip
    res, _ = ask("¿y el cluster Transportation?", access, tmp_path, plan, hist)
    assert res.verified, res.meta["reasons"]
    assert res.meta["plan"]["perimeter"]["filters"] == {"Cluster": "Transportation"} and "13,05 %" in res.answer_md


@pytest.mark.data
def test_by_cluster_after_a_mid_market_answer_stays_mm_cluster(access, tmp_path):
    from app.agents.consulta.v2.perimeter import mm_context

    carried = {"Segment": "MM-PRD"}
    assert mm_context("¿y por cluster?", carried) and not mm_context("¿y el cluster Transportation?", carried)
    assert mm_context("el cluster Transportation de Mid Market", None)
