"""«¿y por Sub-CG?» keeps the previous turn's metric(s), comparison, order and perimeter and changes ONLY the group_by
(it used to be left to the planner, which sometimes switched the metric). Deterministic: no LLM involved.

TRACE: REQ FR-11 (TDS §7); ADR-0025; fit audit follow-up «¿y por Sub-CG?»
"""

from __future__ import annotations

import pytest

from app.agents.consulta.v2.adapter import EngineDataAccess
from app.agents.consulta.v2.followup import _REGROUP, resolve_follow_up
from app.agents.consulta.v2.planner import validate_plan


@pytest.mark.parametrize(
    "q",
    [
        "¿y por Sub-CG?",
        "y por cluster",
        "ahora por Service Group",
        "desglósalo por cluster",
        "¿Y a nivel de Sub-CG?",
    ],
)
def test_regroup_forms(q):
    assert _REGROUP.match(q)


@pytest.mark.parametrize("q", ["¿y el B2B?", "¿y JMP?", "¿y el año pasado?", "Revenue por Sub-CG"])
def test_not_a_regroup(q):
    assert not _REGROUP.match(q)


@pytest.fixture(scope="module")
def access(real_tools):
    return EngineDataAccess(real_tools)


def _prev(access, q, **raw):
    plan = validate_plan({"perimeter": {"filters": {}}, **raw}, q, access)
    return [(q, "x", plan.model_dump())], plan


def _follow(access, hist, q):
    return resolve_follow_up(q, hist, access, lambda *a: None)


@pytest.mark.data
def test_vs_plan_comparison_keeps_the_metric_and_changes_only_the_dimension(access):
    hist, prev = _prev(access, "Compara el Revenue frente al plan por cluster", intent="comparacion",
                       metrics=["Revenue B/(W) Plan"], group_by=["Cluster"])  # fmt: skip
    plan = _follow(access, hist, "¿y por Sub-CG?")
    assert plan is not None
    assert plan.group_by == ["Sub-CG"]
    assert (plan.intent, plan.metrics, plan.order, plan.perimeter) == (
        prev.intent,
        prev.metrics,
        prev.order,
        prev.perimeter,
    )


@pytest.mark.data
def test_margin_ranking_keeps_metric_order_n_and_perimeter(access):
    hist, prev = _prev(access, "¿Qué clientes de Life Sciences tienen peor CCI% vs plan?", intent="ranking_desviacion",
                       metrics=["CCI% B/(W) Plan"], group_by=["Master Client Level 1 Name"], n=3, order="asc",
                       perimeter={"filters": {"Sub-CG": "LS"}})  # fmt: skip
    plan = _follow(access, hist, "y por cluster")
    assert plan is not None and plan.group_by == ["Cluster"]
    assert plan.metrics == ["CCI% B/(W) Plan"] and plan.n == 3 and plan.order == "asc"
    assert plan.perimeter.filters == {"Sub-CG": "LS"} and plan.intent == "ranking_desviacion"


@pytest.mark.data
def test_lfy_comparison_stays_lfy_after_regroup(access):
    hist, prev = _prev(access, "Revenue frente al año pasado por cluster", intent="comparacion",
                       metrics=["Revenue B/(W) LFY", "Rev GILC%"], group_by=["Cluster"], order="abs")  # fmt: skip
    plan = _follow(access, hist, "¿y por Sub-CG?")
    assert plan is not None and plan.group_by == ["Sub-CG"]
    assert plan.metrics == ["Revenue B/(W) LFY", "Rev GILC%"] and plan.order == prev.order


@pytest.mark.data
def test_a_single_value_becomes_the_same_metric_grouped(access):
    hist, _ = _prev(access, "¿Cuál es el CCI% de Top Client?", intent="valor", metrics=["CCI%"],
                    perimeter={"filters": {"Sub-CG": "Top Client"}})  # fmt: skip
    plan = _follow(access, hist, "¿y por cluster?")
    assert plan is not None and plan.metrics == ["CCI%"] and plan.group_by == ["Cluster"]
    assert plan.intent == "comparacion" and plan.perimeter.filters == {"Sub-CG": "Top Client"}


@pytest.mark.data
def test_regroup_is_deterministic_and_chains(access):
    hist, _ = _prev(access, "Revenue vs plan por cluster", intent="comparacion",
                    metrics=["Revenue B/(W) Plan"], group_by=["Cluster"])  # fmt: skip
    first = _follow(access, hist, "¿y por Sub-CG?")
    assert first == _follow(access, hist, "¿y por Sub-CG?")
    second = _follow(access, [("¿y por Sub-CG?", "x", first.model_dump())], "y por Service Group")
    assert second is not None and second.group_by == ["Service Group"] and second.metrics == first.metrics


@pytest.mark.data
def test_clients_drill_and_unknown_dimension_are_not_regroups(access):
    hist, _ = _prev(access, "Revenue vs plan por cluster", intent="comparacion",
                    metrics=["Revenue B/(W) Plan"], group_by=["Cluster"])  # fmt: skip
    drill = _follow(access, hist, "¿y por cliente?")
    assert drill is not None and drill.follow_up_of == "previa" and drill.group_by != ["Cluster"]
    # bank baseline 2026-10-28 (P2): «por cliente» keeps the WHOLE previous perimeter and metric; it no longer takes
    # the first row of the previous table as a new perimeter (that invented Portfolio = PTF.JMP in CT-25)
    assert not drill.perimeter.filters and drill.metrics == ["Revenue B/(W) Plan"]
    assert _follow(access, hist, "¿y por zumbido?") is None
