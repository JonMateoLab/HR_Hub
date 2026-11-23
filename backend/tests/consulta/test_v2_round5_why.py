"""Round 5 (qset 2026-10-29), porque: S108 «¿Por qué tenemos tanto Missing Rev este mes?» answered with the Revenue/Sales/CCI% bridge (no Missing Rev
by Service Group); S117 «NS: por qué cae LS frente a LFY» listed clients without the GILC% of the perimeter (-13,10 %).

TRACE: REQ FR-11; ADR-0025; qset round 5 (S108 S117)
"""

from __future__ import annotations

import pytest

from app.agents.consulta.v2.adapter import EngineDataAccess
from tests.consulta.v2_bank import ask


@pytest.fixture(scope="module")
def access(real_tools):
    return EngineDataAccess(real_tools)


@pytest.mark.data
def test_s108_why_so_much_missing_rev_is_where_it_sits(access, tmp_path):
    bad = {"intent": "causas", "metrics": ["Revenue"], "perimeter": {"filters": {}}}
    res, _ = ask("¿Por qué tenemos tanto Missing Rev este mes?", access, tmp_path, bad)
    assert res.verified, res.meta["reasons"]
    assert res.meta["plan"]["intent"] == "composicion" and res.meta["plan"]["metrics"] == ["Missing Revenues"]
    assert "739,70" in res.answer_md and "CON" in res.answer_md and "1.253,61" in res.answer_md


@pytest.mark.data
def test_s117_why_does_ls_fall_vs_lfy_carries_the_gilc_of_the_perimeter(access, tmp_path):
    plan = {"intent": "ranking_desviacion", "metrics": ["Revenue B/(W) LFY", "Rev GILC%"], "group_by": ["Master Client Level 1 Name"], "order": "asc",
            "perimeter": {"filters": {"Sub-CG": "LS"}}}  # fmt: skip
    res, _ = ask("por qué cae LS frente a LFY", access, tmp_path, plan)
    assert res.verified, res.meta["reasons"]
    assert "−13,10 %" in res.answer_md and "DAIICHI" in res.answer_md
