"""Round 3, P11 (qset 2026-10-28): extremes over ALL the groups (S310 named Construction as the lowest cluster CCI%: the
lowest is Transportation) and «backlog por trimestre» = the four Current FYQn columns as a chart (S311 said «solo Q1»).

TRACE: REQ FR-11, FR-13 (TDS §7); K-051; ADR-0025; qset TRIAGE P11 (S310 S311)
"""

from __future__ import annotations

import pytest

from app.agents.consulta.v2 import rules as R
from app.agents.consulta.v2.adapter import EngineDataAccess
from tests.consulta.v2_bank import ask


@pytest.mark.parametrize("q", ["gráfico de backlog por trimestre", "¿Cómo se reparte el backlog por trimestres?", "backlog trimestral"])
def test_backlog_by_quarter_is_recognised(q):
    assert R.wants_backlog_by_quarter(q)


@pytest.mark.parametrize("q", ["¿Cuántos meses de backlog por trimestre tenemos?", "Backlog total", "ventas por trimestre"])
def test_other_questions_are_not(q):
    assert not R.wants_backlog_by_quarter(q)


@pytest.fixture(scope="module")
def access(real_tools):
    return EngineDataAccess(real_tools)


@pytest.mark.data
def test_s310_the_lowest_cluster_is_transportation_and_pharma_is_listed(access, tmp_path):
    plan = {"intent": "comparacion", "metrics": ["CCI%", "CCI% Plan"], "group_by": ["Cluster"], "perimeter": {"filters": {}}}
    res, cli = ask("gráfico de CCI% por cluster contra el plan", access, tmp_path, plan)
    assert res.verified, res.meta["reasons"]
    assert "Transportation 13,05 %" in res.answer_md and "Pharma 34,55 %" in res.answer_md
    assert "menor: Transportation (13,05 %)" in res.answer_md
    assert cli.calls == ["planner"]  # the listing is the engine's sentence


@pytest.mark.data
def test_s311_backlog_by_quarter_lists_the_four_quarters_and_draws_them(access, tmp_path):
    plan = {"intent": "composicion", "metrics": ["Current FYQ1 Backlog", "Current FYQ2 Backlog", "Current FYQ3 Backlog", "Current FYQ4 Backlog"],
            "group_by": ["Quarter"], "perimeter": {"filters": {}}}  # fmt: skip
    res, _ = ask("gráfico de backlog por trimestre", access, tmp_path, plan)
    assert res.verified, res.meta["reasons"]
    for must in ("Q1 122.848,23 k$", "Q2 135.822,82 k$", "Q3 103.661,17 k$", "Q4 86.382,59 k$", "448.714,81 k$"):
        assert must in res.answer_md, (must, res.answer_md)
    assert "solo trae un trimestre" not in res.answer_md
    assert any(c.get("type") == "chart" for c in res.components)
