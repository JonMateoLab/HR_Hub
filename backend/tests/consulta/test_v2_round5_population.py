"""Round 5 (qset 2026-10-29), S086 «¿Cuántos clientes están a cero de Revenue?»: answered 225 de 430 because the groups of a P&L
listing included clients with only Missing Rev / EAC rows (no P&L row at all); the population is the clients with P&L rows (MMB):
172 of 377 (Not Assigned apart).

TRACE: REQ FR-11 (TDS §7); ADR-0025, ADR-0024; qset round 5 (S086)
"""

from __future__ import annotations

import pytest

from app.agents.consulta.v2.adapter import EngineDataAccess
from app.analysis.contracts import AggregateRequest
from tests.consulta.v2_bank import ask


@pytest.fixture(scope="module")
def access(real_tools):
    return EngineDataAccess(real_tools)


@pytest.mark.data
def test_groups_of_a_pnl_listing_are_the_clients_with_pnl_rows(access):
    res = access.aggregate(AggregateRequest(metrics=["Revenue"], group_by=["Master Client Level 1 Name"]))
    assert res.rows_total == 378  # was 432: 54 clients with only Missing Rev / EAC rows
    assert res.total["Revenue"] == pytest.approx(68491.32, abs=0.01)  # the totals do not change
    mr = access.aggregate(AggregateRequest(metrics=["Missing Revenues"], group_by=["Master Client Level 1 Name"]))
    assert mr.rows_total > 0  # a measure of another row type keeps its own groups


@pytest.mark.data
def test_s086_clients_at_zero_revenue(access, tmp_path):
    plan = {"intent": "ranking_desviacion", "metrics": ["Revenue"], "group_by": ["Master Client Level 1 Name"], "order": "desc",
            "condition": {"metric": "Revenue", "op": "==", "value": 0.0, "count": True}, "perimeter": {"filters": {}}}  # fmt: skip
    res, _ = ask("¿Cuántos clientes están a cero de Revenue?", access, tmp_path, plan)
    assert res.verified, res.meta["reasons"]
    assert "172 de 377" in res.answer_md or "173 de 378" in res.answer_md, res.answer_md[:200]
