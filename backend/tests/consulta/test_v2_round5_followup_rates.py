"""Round 5 (qset 2026-10-29), M37.T3: «¿y sin pequeñas cuentas?» after a Sales GILC% answer returned the plan bridge (-11.345,98 k$)
instead of the Sales GILC% of the perimeter without the bucket.

TRACE: REQ FR-11 (TDS §7); ADR-0025; qset round 5 (M37)
"""

from __future__ import annotations

import pytest

from app.agents.consulta.v2.adapter import EngineDataAccess
from app.analysis.contracts import Plan
from tests.consulta.v2_bank import ask


@pytest.fixture(scope="module")
def access(real_tools):
    return EngineDataAccess(real_tools)


@pytest.mark.data
def test_m37_t3_without_small_accounts_keeps_the_gilc_metric(access, tmp_path):
    prev = Plan.model_validate({"intent": "valor", "metrics": ["Sales Restated", "Sales Prior Year", "Sales B/(W) LFY", "Sales GILC%"],
                                "perimeter": {"filters": {}}}).model_dump()  # fmt: skip
    hist = [("GILC", "x", prev)]
    res, _ = ask("¿y sin pequeñas cuentas?", access, tmp_path, None, hist)
    assert res.verified, res.meta["reasons"]
    assert "−5,40 %" in res.answer_md or "-5,40 %" in res.answer_md
    assert "pequeñas cuentas" in res.answer_md.lower()


def test_verifier_rejects_the_bridge_after_a_rate():
    from app.agents.consulta.v2 import semcheck as SC

    prev = Plan.model_validate({"intent": "valor", "metrics": ["Sales GILC%"], "perimeter": {"filters": {}}}).model_dump()
    bridge = Plan.model_validate({"intent": "puente_desviacion", "metrics": ["Sales"], "perimeter": {"filters": {}}})
    assert SC.followup_reasons("¿y sin pequeñas cuentas?", bridge, [("GILC", "x", prev)])
