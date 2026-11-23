"""Round 6, P6 (qset2 design half): false honest-no / false scope denials. The denial is owned by the catalog
(alert rules, reconciliation, Not Assigned rows, backlog quarters), never by the writer.

TRACE: REQ FR-11 (TDS §7); ADR-0025; qset2 TRIAGE P6
"""

from __future__ import annotations

import pytest

from app.agents.consulta.v2.adapter import EngineDataAccess
from tests.consulta.v2_bank import ask


@pytest.fixture(scope="module")
def access(real_tools):
    return EngineDataAccess(real_tools)


@pytest.mark.data
def test_s126_alerts_of_one_metric_family_are_that_rules_alerts(access, tmp_path):
    q = "cuantas alertas de missing rev hay y de cuanto la mayor?"
    # the planner's plan of the failing run (alertas + Missing Revenues): the family is read from the question
    res, _ = ask(q, access, tmp_path, {"intent": "alertas", "metrics": ["Missing Revenues"], "perimeter": {"filters": {}}})
    assert res.verified, res.meta["reasons"]
    assert res.meta["plan"]["alert_family"] == "missing"
    assert "Alertas de Missing Rev" in res.answer_md and "Missing Rev &gt; 100" not in res.answer_md
    assert "Sales B/(W)" not in res.answer_md  # the other rules are not this family


@pytest.mark.data
@pytest.mark.parametrize(
    "q,plan",
    [
        ("cuadra el portal con el PRD oficial?", {"intent": "fuera_de_alcance"}),
        ("que hojas no llegan al 100 y por que", {"intent": "sin_fuente", "topic": "hojas"}),
    ],
)
def test_reconciliation_is_never_a_denial(access, tmp_path, monkeypatch, q, plan):
    from app.paths import REPORTS_DIR

    if not (REPORTS_DIR / "reconciliation.json").exists():
        pytest.skip("no reports/reconciliation.json for this load")
    monkeypatch.setattr(access.state, "reports_dir", REPORTS_DIR)
    res, cli = ask(q, access, tmp_path, plan)
    assert res.verified, res.meta["reasons"]
    assert cli.calls == ["planner"]  # the engine's own sentence, no writer
    assert "98,36 %" in res.answer_md and "90,41 %" in res.answer_md and "10 de 12" in res.answer_md
    assert "reclasific" in res.answer_md.lower() or "clasifican distinto" in res.answer_md.lower()


@pytest.mark.data
def test_backlog_by_quarter_of_a_client_is_never_sin_fuente(access, tmp_path):
    res, _ = ask("mahou backlog por trimestre del año en curso", access, tmp_path, {"intent": "composicion", "metrics": ["Current FYQ1 Backlog", "Current FYQ2 Backlog", "Current FYQ3 Backlog", "Current FYQ4 Backlog"], "perimeter": {"filters": {"Master Client Level 1 Name": "Mahou"}}})
    assert res.verified, res.meta["reasons"]
    assert res.meta["plan"]["metrics"][0].startswith("Current FYQ1") and res.meta["plan"]["perimeter"]["filters"]
    assert "1.601,61 k$" in res.answer_md


@pytest.mark.data
def test_scopeless_status_is_the_labelled_overview_not_a_denial(access, tmp_path):
    res, _ = ask("como vamos?", access, tmp_path, {"intent": "sin_fuente", "topic": "estado general del cierre"})
    assert res.verified, res.meta["reasons"]
    assert res.meta["plan"]["intent"] == "valor" and "Asumo el cierre completo" in res.answer_md


@pytest.mark.data
def test_s153_not_assigned_is_the_client_value_whose_plan_is_asked(access, tmp_path):
    # the planner's failing plan: a breakdown by Client Classification of the small-accounts perimeter
    plan = {"intent": "composicion", "metrics": ["Revenue"], "group_by": ["Client Classification"], "perimeter": {"filters": {"Sub-Ind": "0"}}}
    res, _ = ask("que parte del plan sin cliente es Not Assigned?", access, tmp_path, plan)
    assert res.verified, res.meta["reasons"]
    assert "29.908,58 k$" in res.answer_md and "5.545,28 k$" in res.answer_md


@pytest.mark.data
def test_c10_the_third_of_the_list_with_a_metric_is_the_third_row(access, tmp_path):
    from app.analysis.contracts import Plan

    top = Plan.model_validate({"intent": "ranking_desviacion", "metrics": ["Revenue"], "group_by": ["Master Client Level 1 Name"],
                               "n": 5, "order": "desc", "perimeter": {"filters": {}}}).model_dump()  # fmt: skip
    hist = [("top 5 clientes por revenue", "x", top)]
    wrong = {"intent": "valor", "metrics": ["Total Backlog"], "perimeter": {"filters": {"Master Client Level 1 Name": "SANOFI"}}}  # the planner's 4th row
    res, cli = ask("el tercero cuanto backlog tiene?", access, tmp_path, wrong, hist)
    assert res.verified, res.meta["reasons"]
    assert "AMADEUS" in res.answer_md.upper() and "SANOFI" not in res.answer_md.upper() and "180.691,82 k$" in res.answer_md
    assert "planner" not in cli.calls  # the list's position, no planner


@pytest.mark.data
def test_c06_a_level_metric_follow_up_after_a_deviation_ranking_ranks_the_biggest(access, tmp_path):
    from app.analysis.contracts import Plan

    prev = Plan.model_validate({"intent": "ranking_desviacion", "metrics": ["Revenue B/(W) Plan"], "group_by": ["Master Client Level 1 Name"],
                                "n": 5, "order": "asc", "perimeter": {"block": "JC"}}).model_dump()  # fmt: skip
    res, _ = ask("y missing rev?", access, tmp_path, None, [("que clientes la explican", "x", prev)])
    assert res.verified, res.meta["reasons"]
    assert res.meta["plan"]["order"] == "desc"


def test_y_ele_after_accenture_edge_keeps_mid_market_and_swaps_only_the_value():
    """Bank MM-18 (R6): «¿y ELE?» after «¿y solo Accenture Edge?» inside MM-PRD is ELE within MM-PRD, never all of ELE."""
    from app.agents.consulta.v2 import followup as F
    from app.agents.consulta.v2 import semcheck as SC
    from app.agents.consulta.v2.adapter import default_data_access
    from app.analysis.contracts import Plan

    from app.api.state import NoLoadError

    try:
        d = default_data_access()
    except NoLoadError:
        pytest.skip("needs a loaded close (Book1 not available)")
    prev = Plan.model_validate(
        {"intent": "valor", "metrics": ["Revenue B/(W) Plan", "Revenue", "Revenue Plan"],
         "perimeter": {"filters": {"Segment": "MM-PRD", "Segment Classification-NEW": "Accenture Edge"}}}
    )  # fmt: skip
    try:
        plan = F._sibling_swap("¿y ELE?", prev, d)
    except NoLoadError:
        pytest.skip("needs a loaded close (Book1 not available)")
    assert plan is not None
    assert plan.perimeter.filters == {"Segment": "MM-PRD", "Segment Classification-NEW": "ELE"}
    assert F._sibling_swap("¿y Accenture Edge?", prev, d) is None  # same value: not a swap
    # the verifier rejects the planner's reading that silently drops MM-PRD
    wrong = prev.model_copy(update={"perimeter": prev.perimeter.model_copy(update={"filters": {"Segment Classification-NEW": "ELE"}})})
    hist = [("¿y solo Accenture Edge?", "…", prev.model_dump())]
    assert any("deja de filtrar Segment" in r for r in SC.followup_reasons("¿y ELE?", wrong, hist))
    assert not any("deja de filtrar" in r for r in SC.followup_reasons("¿y ELE?", plan, hist))


@pytest.mark.parametrize(
    ("q", "op"),
    [("only the negatives", "<"), ("solo los positivos", ">"), ("¿y los que van por encima del plan?", ">"), ("solo los que están por debajo", "<")],
)
def test_sign_follow_up_is_a_condition_on_the_previous_listing(q, op):
    """qset2 C19 (R6): «only the negatives» after a Sub-CG listing kept CGS +2.854,14 k$: it is a condition, not an order."""
    from app.agents.consulta.v2 import followup as F
    from app.agents.consulta.v2.adapter import default_data_access
    from app.analysis.contracts import Plan

    prev = Plan.model_validate({"intent": "comparacion", "metrics": ["Revenue B/(W) Plan"], "group_by": ["Sub-CG"]})
    plan = F._sign_filter(q, [("revenue vs plan por sub-cg", "…", prev.model_dump())], default_data_access())
    assert plan is not None and plan.condition is not None
    assert (plan.condition.metric, plan.condition.op, plan.condition.value) == ("Revenue B/(W) Plan", op, 0.0)
    assert plan.group_by == ["Sub-CG"]
