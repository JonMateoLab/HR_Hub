"""Round 5 (qset 2026-10-29), M08.T3 «¿cuál es la más grave de las dos?» after the alerts of BP and of JC: answered as a Revenue B/(W)
Plan comparison (BP -631,50 vs JC -850,92), not as alerts. The graver alert is JC's Sales -2.880,33 k$ (ALERTA).

TRACE: REQ FR-11; ADR-0025; qset round 5 (M08)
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
def test_m08_t3_the_graver_alert_of_two_blocks(access, tmp_path):
    h = [
        ("alertas de BP", "x", Plan.model_validate({"intent": "alertas", "perimeter": {"block": "BP"}}).model_dump()),
        ("¿y las de JC?", "x", Plan.model_validate({"intent": "alertas", "perimeter": {"block": "JC"}}).model_dump()),
    ]
    res, cli = ask("¿cuál es la más grave de las dos?", access, tmp_path, None, h)
    assert res.verified, res.meta["reasons"]
    assert res.meta["plan"]["intent"] == "alertas"
    assert "2.880,33" in res.answer_md and "JC" in res.answer_md and "más grave" in res.answer_md
    assert cli.calls == []


def test_verifier_rejects_a_severity_question_answered_with_a_metric_pair():
    from app.agents.consulta.v2 import semcheck as SC

    prev = Plan.model_validate({"intent": "alertas", "perimeter": {"block": "JC"}}).model_dump()
    pair = Plan.model_validate({"intent": "comparacion", "metrics": ["Revenue B/(W) Plan"], "perimeter": {"filters": {}}})
    assert SC.followup_reasons("¿cuál es la más grave de las dos?", pair, [("alertas de JC", "x", prev)])
