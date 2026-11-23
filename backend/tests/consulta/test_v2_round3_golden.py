"""Round 3 (2026-10-28), golden regressions of the previous round (35/35 -> 32/35 on the real LLM): Q24 (provenance of a
filter resolved from the previous turn), Q6 (Cluster vs MM-Cluster), Q3 (GILC significance). Built with the plan the
planner would emit and the fake runner: no LLM.

TRACE: REQ FR-11 (TDS §7); ADR-0025; golden Q24, Q6, Q3
"""

from __future__ import annotations

import pytest

from app.agents.consulta.v2 import perimeter as P
from app.agents.consulta.v2 import rules as R
from app.agents.consulta.v2 import semcheck as SC
from app.agents.consulta.v2.adapter import EngineDataAccess
from app.analysis.contracts import Plan
from tests.consulta.v2_bank import ask


@pytest.fixture(scope="module")
def access(real_tools):
    return EngineDataAccess(real_tools)




def test_q24_a_group_of_the_previous_answer_is_the_perimeter_even_when_the_history_carries_no_plan():
    prev = Plan.model_validate({"intent": "ranking_desviacion", "metrics": ["Revenue B/(W) Plan"],
                                "group_by": ["Sub-CG"], "order": "asc", "perimeter": {"filters": {}}})  # fmt: skip
    cur = Plan.model_validate({"intent": "ranking_desviacion", "metrics": ["Revenue B/(W) Plan"],
                               "group_by": ["Master Client Level 1 Name"], "perimeter": {"filters": {"Sub-CG": "LS"}}})  # fmt: skip
    hist = [("¿Qué Sub CG tiene peor Revenue frente al plan?", "LS")]
    assert SC.perimeter_reasons("¿qué clientes lo explican?", cur, hist, None)  # without the recovered plan
    assert SC.perimeter_reasons("¿qué clientes lo explican?", cur, hist, None, prev_plan=prev) == []



@pytest.mark.data
def test_q24_clients_that_explain_the_worst_sub_cg_keep_the_referent_of_the_previous_turn(access, tmp_path):
    prev_plan = {"intent": "ranking_desviacion", "metrics": ["Revenue B/(W) Plan"], "group_by": ["Sub-CG"],
                 "order": "asc", "n": 3, "perimeter": {"filters": {}}}  # fmt: skip
    hist = [("¿Qué Sub CG tiene peor Revenue frente al plan?", "El Sub-CG con peor Revenue vs plan es LS.")]
    res, cli = ask("¿qué clientes lo explican?", access, tmp_path, prev_plan, hist)
    assert res.verified, res.meta["reasons"]
    assert res.meta["plan"]["perimeter"]["filters"] == {"Sub-CG": "LS"}




class _Values:
    VALUES = {"Cluster": ["Pharma", "Transportation", "Consumer"], "MM-Cluster": ["Transportation", "Consumer", "PRD-Portugal"]}

    def dimension_values(self, dim, limit=40):
        return self.VALUES[dim]


def test_q6_cluster_label_of_a_mid_market_question_is_the_mm_cluster():
    f = {"Cluster": "Transportation", "Segment": "MM-PRD"}
    assert P.repair_perimeter(f, "¿Cómo está Transportation en Mid Market?", None, _Values()) == {
        "MM-Cluster": "Transportation", "Segment": "MM-PRD"}  # fmt: skip
    assert P.repair_perimeter({"Cluster": "Pharma"}, "¿Cómo está Pharma en Mid Market?", None, _Values()) == {"Cluster": "Pharma"}
    assert P.repair_perimeter({"Cluster": "Transportation"}, "¿Cómo está Transportation?", None, _Values()) == {"Cluster": "Transportation"}



@pytest.mark.data
@pytest.mark.parametrize("cluster_dim", ["MM-Cluster", "Cluster"])
def test_q6_transportation_in_mid_market_is_the_mm_cluster_whatever_the_planner_wrote(access, tmp_path, cluster_dim):
    """The real planner wrote `Cluster` (the label exists in both hierarchies): 521,34 k$ / 3,27 % instead of the
    Mid Market node 511,10 k$ / 2,16 %."""
    plan = {"intent": "valor", "metrics": ["Revenue", "Revenue B/(W) Plan", "Sales", "CCI%"],
            "perimeter": {"filters": {"Segment": "MM-PRD", cluster_dim: "Transportation",
                                      "Segment Classification-NEW": "Accenture Edge"}}}  # fmt: skip
    res, _ = ask("¿Cómo está Transportation en Mid Market (Accenture Edge)?", access, tmp_path, plan)
    assert res.verified, res.meta["reasons"]
    assert res.meta["plan"]["perimeter"]["filters"]["MM-Cluster"] == "Transportation"
    for must in ("511,10 k$", "2,16 %"):
        assert must in res.answer_md, must




def test_q3_english_product_words_are_not_typos():
    assert R.fold_typos("¿Cuál es el GILC% de Revenue de Top Clients?") == "¿Cuál es el GILC% de Revenue de Top Clients?"
    assert R.fold_typos("top 3 cleintes") == "top 3 clientes"



@pytest.mark.data
def test_q3_gilc_of_top_client_revenue_is_shown(access, tmp_path):
    plan = {"intent": "valor", "metrics": ["Rev GILC%"], "perimeter": {"filters": {"Sub-CG": "Top Client"}}}
    res, _ = ask("¿Cuál es el GILC% de Revenue de Top Clients?", access, tmp_path, plan)
    assert res.verified, res.meta["reasons"]
    assert "4,01 %" in res.answer_md
