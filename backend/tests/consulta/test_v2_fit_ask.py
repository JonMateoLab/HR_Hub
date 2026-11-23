"""Fit audit #4 / #5 (2026-10-28): the Ask answer never draws a 1-point chart (a value / KPI instead), never truncates
a multi-metric answer, and every metric the question names is in the plan and in the answer.

TRACE: REQ FR-13 (TDS §7); ADR-0025; fit audit #4, #5
"""

from __future__ import annotations

import pytest

from app.agents.consulta.v2 import guards as G
from app.agents.consulta.v2 import semcheck as SC
from app.analysis.analyzer import analyze
from app.analysis.contracts import Evidence, Finding, Plan
from app.analysis.visual_policy import load_policy, select_rules
from tests.analysis.conftest import gathered, result


def F(kind, **data):
    return Finding(id="H1", kind=kind, facts=[], text_hint="", data=data)


def pick(intent, finding, periods=1):
    return [r.id for r, _ in select_rules(Plan(intent=intent), Evidence(periods=periods), [finding])]


# ---------------------------------------------------------------- #4 never a 1-point chart
@pytest.mark.parametrize(
    "intent,kind",
    [("ranking_desviacion", "ranking"), ("comparacion", "comparison"), ("composicion", "composition"),
     ("valor", "trend")],
)  # fmt: skip
def test_no_chart_with_fewer_than_two_drawn_points(intent, kind):
    key = "groups" if kind == "composition" else "points"
    one = F(kind, group_count=11, **{key: [{"label": "LS", "value": -1.0}]})  # 11 groups queried, 1 drawn
    chosen = select_rules(Plan(intent=intent), Evidence(periods=3), [one])
    assert all(r.component.type != "chart" for r, _ in chosen)


def test_a_ranking_that_shows_one_group_is_a_kpi_not_a_chart():
    one = F("ranking", group_count=11, points=[{"label": "LS", "value": -1.0}])
    assert pick("ranking_desviacion", one) == ["ranking-single-kpi"]
    two = F(
        "ranking", group_count=11, points=[{"label": "LS", "value": -1.0}, {"label": "CGS", "value": 2.0}]
    )
    assert pick("ranking_desviacion", two) == ["ranking-bar"]
    assert pick("comparacion", F("comparison", group_count=5, points=[{"label": "A", "value": 1.0}])) == [
        "compare-single-kpi"
    ]


def test_policy_has_no_chart_rule_that_could_bypass_the_floor():
    # the floor is enforced in the visualizer, not only by each rule's min_groups
    for r in load_policy().rules:
        if r.component.type == "chart":
            assert r.when.max_points is None


def test_analyzer_worst_group_carries_the_filter_for_its_kpi():
    rows = [("LS", {"Revenue B/(W) Plan": -50.0}), ("CGS", {"Revenue B/(W) Plan": 40.0}),
            ("TRV", {"Revenue B/(W) Plan": -20.0})]  # fmt: skip
    res = result(["Revenue B/(W) Plan"], rows, {"Revenue B/(W) Plan": -30.0}, order="asc")
    g = gathered(Plan(intent="ranking_desviacion", metrics=["Revenue B/(W) Plan"], group_by=["Sub-CG"], n=1,
                      order="asc"), res)  # fmt: skip
    f = next(x for x in analyze(g) if x.kind == "ranking")
    assert f.data["single_group"] == {"Sub-CG": "LS"} and len(f.data["points"]) == 1
    assert pick("ranking_desviacion", f) == ["ranking-single-kpi"]


# ---------------------------------------------------------------- #5 every requested metric, no truncation
def test_requested_metrics_one_per_family_in_order():
    assert G.requested_metrics("Revenue y CCI% por cluster") == ["Revenue", "CCI%"]
    # «margen» is the RATE (CCI%) once the semantic layer lists it as a CCI% synonym (bank baseline 2026-10-28, P4);
    # either way it is ONE margin-family metric after Sales and Revenue
    assert G.requested_metrics("Sales, Revenue y el margen por Sub-CG") in (
        ["Sales", "Revenue", "Contract CI"],
        ["Sales", "Revenue", "CCI%"],
    )
    assert len(G.requested_metrics("Revenue vs plan por cluster")) == 1
    # «Revenue» inside «Missing Revenue» is not a second metric
    assert G.requested_metrics("¿Cuánto Missing Revenue hay y en qué Service Groups?") == ["Missing Revenues"]


def test_detail_text_names_every_requested_metric_per_row_and_all_groups_in_table():
    ms = ["Revenue", "CCI%"]
    rows = [(f"C{i}", {"Revenue": 100.0 - i, "CCI%": 0.3}) for i in range(17)]
    res = result(ms, rows, {"Revenue": 900.0, "CCI%": 0.3}, group_by=("Cluster",),
                 units={"Revenue": "k$", "CCI%": "ratio"})  # fmt: skip
    g = gathered(Plan(intent="detalle", metrics=ms, group_by=["Cluster"]), res)
    f = next(x for x in analyze(g) if x.kind == "ranking")
    assert f.data["metrics"] == ms and f.data["shown"] == 17 and f.data["group_count"] == 17
    assert "Revenue" in f.text_hint and "CCI%" in f.text_hint and "de 17 grupos" not in f.text_hint


def _plan(metrics, intent="detalle"):
    return Plan(intent=intent, metrics=metrics, group_by=["Cluster"])


def test_verifier_rejects_an_answer_that_declines_a_requested_metric():
    q = "Revenue y CCI% por cluster"
    md = "**Top Client** lidera el Revenue con **24.497,70 k$**.\n\nEl CCI% por cluster no viene en este paquete, así que no puedo darlo."
    reasons = SC.requested_metric_reasons(q, _plan(["Revenue"], "comparacion"), md, [])
    assert any("margin" in r and "plan" in r for r in reasons)  # the plan dropped the second metric
    reasons = SC.requested_metric_reasons(q, _plan(["Revenue", "CCI%"]), md, [])
    assert any("no tiene margin" in r for r in reasons)


def test_verifier_rejects_an_answer_that_never_shows_a_requested_metric():
    q = "Revenue y CCI% por cluster"
    md = "**Top Client** lidera con **24.497,70 k$**."
    assert any(
        "no muestra margin" in r for r in SC.requested_metric_reasons(q, _plan(["Revenue", "CCI%"]), md)
    )


def test_verifier_accepts_the_metric_shown_by_a_table_component():
    q = "Revenue y CCI% por cluster"
    md = "**Top Client** lidera con **24.497,70 k$**. La tabla detalla los clusters."
    table = {"type": "table", "title": "Revenue, CCI% por Cluster",
             "columns": [{"key": "Revenue", "label": "Revenue"}, {"key": "CCI%", "label": "CCI%"}]}  # fmt: skip
    assert SC.requested_metric_reasons(q, _plan(["Revenue", "CCI%"]), md, [table]) == []


def test_verifier_single_metric_questions_are_not_affected():
    assert (
        SC.requested_metric_reasons("Revenue por cluster", _plan(["Revenue"], "comparacion"), "x", []) == []
    )


def test_verifier_flags_a_truncated_table():
    t = {"type": "table", "rows": [{}] * 12, "rows_total": 17}
    assert SC.truncation_reasons(_plan(["Revenue", "CCI%"]), [t])
    assert not SC.truncation_reasons(
        Plan(intent="detalle", metrics=["Revenue"], group_by=["Cluster"], n=12), [t]
    )
    assert not SC.truncation_reasons(_plan(["Revenue", "CCI%"]), [{**t, "rows": [{}] * 17}])


# ---------------------------------------------------------------- real Sep FY27 load (data lane)
@pytest.fixture(scope="module")
def access(real_tools):
    from app.agents.consulta.v2.adapter import EngineDataAccess

    return EngineDataAccess(real_tools)


def _components(access, plan):
    from app.agents.consulta.v2.components import ToolsComponentFactory
    from app.analysis.requester import gather
    from app.analysis.visual_policy import visualize

    g = gather(plan, access)
    findings = analyze(g)
    comps, _ = visualize(plan, g.book.evidence(), findings, ToolsComponentFactory(access.tools, g))
    return g, findings, comps


@pytest.mark.data
def test_two_metrics_by_cluster_is_a_complete_table(access):
    from app.agents.consulta.v2.planner import validate_plan

    q = "Revenue y CCI% por cluster"
    plan = validate_plan({"intent": "comparacion", "metrics": ["Revenue"], "group_by": ["Cluster"],
                          "perimeter": {"filters": {}}}, q, access)  # fmt: skip
    assert plan.intent == "detalle" and plan.metrics == ["Revenue", "CCI%"] and plan.n is None
    g, findings, comps = _components(access, plan)
    n_groups = g.results["main"].rows_total
    tables = [c for c in comps if c["type"] == "table"]
    assert len(tables) == 1 and [c["key"] for c in tables[0]["columns"]] == ["Revenue", "CCI%"]
    assert (
        len(tables[0]["rows"]) == n_groups == tables[0]["rows_total"]
    )  # nothing cut (the audit lost 5 of 17)
    assert not SC.truncation_reasons(plan, comps)
    assert not any(c["type"] == "chart" for c in comps)


@pytest.mark.data
def test_worst_sub_cg_is_a_kpi_card_of_that_group(access):
    from app.agents.consulta.v2.planner import validate_plan

    plan = validate_plan({"intent": "ranking_desviacion", "metrics": ["Revenue B/(W) Plan"], "n": 1,
                          "order": "asc", "group_by": ["Sub-CG"], "perimeter": {"filters": {}}},
                         "¿Cuál es el peor Sub CG?", access)  # fmt: skip
    _, findings, comps = _components(access, plan)
    ranking = next(f for f in findings if f.kind == "ranking")
    worst = ranking.data["single_group"]["Sub-CG"]
    assert [c["type"] for c in comps] == ["kpi"]  # not a chart of one bar
    assert worst in comps[0]["label"]
