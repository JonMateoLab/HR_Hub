"""P2 (bank baseline 2026-10-28): follow-ups keep the conversation state. «¿y por cliente?» keeps the metric and the
previous perimeter (never the first row of the previous table as a new perimeter), uses the metric's natural order,
«quítame las pequeñas cuentas» is the bridge of the same perimeter, «¿y en términos de margen?» is the margin rate by
the same groups; the verifier (h) rejects the baseline answers that lost the state.

TRACE: REQ FR-11 (TDS §7); ADR-0025, ADR-0038 §3; bank baseline 2026-10-28 (P2)
"""

from __future__ import annotations

import pytest

from app.agents.consulta.v2 import semcheck as SC
from app.agents.consulta.v2.adapter import EngineDataAccess
from app.agents.consulta.v2.followup import _SMALL_ACCOUNTS, is_follow_up_question, resolve_follow_up
from app.agents.consulta.v2.planner import validate_plan
from app.analysis.contracts import AggregateRequest
from tests.consulta.v2_bank import FIX, ask_case, plan_of

CLIENT = "Master Client Level 1 Name"


@pytest.mark.parametrize(
    "q",
    [
        "quítame las pequeñas cuentas",
        "¿y sin las pequeñas cuentas?",
        "excluye las pequeñas cuentas",
        "sin pequeñas cuentas",
    ],
)
def test_small_accounts_follow_up_shapes(q):
    assert _SMALL_ACCOUNTS.match(q) and is_follow_up_question(q)


def test_a_full_question_about_small_accounts_is_not_that_follow_up():
    assert not _SMALL_ACCOUNTS.match("Separa las pequeñas cuentas en la desviación de Revenue")
    assert not _SMALL_ACCOUNTS.match("¿Qué son las pequeñas cuentas?")


@pytest.fixture(scope="module")
def access(real_tools):
    return EngineDataAccess(real_tools)


def _hist(access, q, **raw):
    plan = validate_plan({"perimeter": {"filters": {}}, **raw}, q, access)
    return [(q, "x", plan.model_dump())]


def _fu(access, hist, q):
    return resolve_follow_up(q, hist, access, lambda *a: None)


@pytest.mark.data
def test_cl13_by_client_keeps_revenue_and_the_cluster_perimeter(access):
    h = _hist(
        access,
        "Revenue del cluster Pharma",
        intent="valor",
        metrics=["Revenue"],
        perimeter={"filters": {"Cluster": "Pharma"}},
    )
    plan = _fu(access, h, "¿y por cliente?")
    assert (plan.intent, plan.metrics, plan.group_by, plan.order) == (
        "ranking_desviacion",
        ["Revenue"],
        [CLIENT],
        "desc",
    )
    assert plan.perimeter.filters == {"Cluster": "Pharma"}


@pytest.mark.data
def test_rs13_by_client_keeps_the_vs_plan_deviation_and_the_block(access):
    h = _hist(access, "¿Cómo va mi cartera BP en Revenue contra plan?", intent="valor",
              metrics=["Revenue", "Revenue Plan", "Revenue B/(W) Plan"], perimeter={"block": "BP"})  # fmt: skip
    plan = _fu(access, h, "¿y por cliente?")
    assert plan.metrics == ["Revenue B/(W) Plan"] and plan.order == "asc" and plan.perimeter.block == "BP"
    assert plan.intent == "ranking_desviacion" and plan.group_by == [CLIENT]


@pytest.mark.data
def test_ct25_by_client_after_a_portfolio_breakdown_never_takes_the_first_row_as_perimeter(access):
    h = _hist(
        access,
        "Missing Revenue por cartera",
        intent="composicion",
        metrics=["Missing Revenues"],
        group_by=["Portfolio"],
    )
    plan = _fu(access, h, "¿y por cliente?")
    assert plan.perimeter.filters == {} and plan.metrics == ["Missing Revenues"] and plan.order == "desc"
    assert plan.group_by == [CLIENT]


@pytest.mark.data
def test_subject_drill_still_follows_a_singular_referent(access):
    h = _hist(access, "¿Qué Sub-CG tira más del Revenue hacia abajo vs plan?", intent="ranking_desviacion",
              metrics=["Revenue B/(W) Plan"], group_by=["Sub-CG"], n=1, order="asc")  # fmt: skip
    plan = _fu(access, h, "¿qué clientes lo explican?")
    assert plan.perimeter.filters == {"Sub-CG": "LS"} and plan.group_by == [CLIENT]


@pytest.mark.data
def test_by_client_after_a_deviation_by_cluster_keeps_the_whole_perimeter(access):
    h = _hist(
        access,
        "Revenue vs plan por cluster",
        intent="comparacion",
        metrics=["Revenue B/(W) Plan"],
        group_by=["Cluster"],
    )
    plan = _fu(access, h, "¿y por cliente?")
    assert (
        plan.group_by == [CLIENT] and plan.perimeter.filters == {} and plan.metrics == ["Revenue B/(W) Plan"]
    )


@pytest.mark.data
def test_cg29_small_accounts_gives_the_performance_without_them(access):
    h = _hist(
        access,
        "compáralo con plan",
        intent="valor",
        metrics=["Revenue", "Revenue Plan", "Revenue B/(W) Plan"],
    )
    plan = _fu(access, h, "quítame las pequeñas cuentas")
    assert plan.intent == "puente_desviacion" and plan.metrics == ["Revenue"]
    res = access.aggregate(AggregateRequest(metrics=["Revenue B/(W) Plan"], group_by=["Sub-CG"]))
    perf = sum(r.values["Revenue B/(W) Plan"] for r in res.rows if r.group["Sub-CG"] != "0")
    assert round(perf, 2) == -300.09


@pytest.mark.data
def test_mm19_says_when_the_perimeter_has_no_small_accounts(access, tmp_path):
    h = _hist(access, "¿Cumple el plan Mid Market en Revenue?", intent="valor",
              metrics=["Revenue", "Revenue Plan", "Revenue B/(W) Plan"], perimeter={"filters": {"Segment": "MM-PRD"}})  # fmt: skip
    res, cli = ask_case("MM-19", access, tmp_path, history=h)
    assert res.verified and cli.calls == ["writer"]  # resolved without the planner
    assert "Sin bucket de pequeñas cuentas" in res.answer_md and "−732,31 k$" in res.answer_md


@pytest.mark.data
def test_mt23_margin_follow_up_is_the_margin_rate_by_the_same_clients(access):
    h = _hist(access, "¿Qué cliente explica la caída de Revenue en LS frente al plan?", intent="ranking_desviacion",
              metrics=["Revenue B/(W) Plan"], group_by=[CLIENT], n=3, order="asc", perimeter={"filters": {"Sub-CG": "LS"}})  # fmt: skip
    plan = _fu(access, h, "¿y en términos de margen?")
    assert (
        plan.metrics == ["CCI% B/(W) Plan"]
        and plan.group_by == [CLIENT]
        and plan.perimeter.filters == {"Sub-CG": "LS"}
    )
    assert plan.intent == "ranking_desviacion" and plan.order == "asc"


# ---------------------------------------------------------------- verifier (h): the baseline answers are rejected
@pytest.mark.data
def test_cl13_baseline_bridge_is_rejected(access):
    h = _hist(
        access,
        "Revenue del cluster Pharma",
        intent="valor",
        metrics=["Revenue"],
        perimeter={"filters": {"Cluster": "Pharma"}},
    )
    reasons = SC.check(FIX["CL-13"]["question"], plan_of("CL-13"), FIX["CL-13"]["answer_md"], access, h)
    assert any("desglose por" in r and CLIENT in r for r in reasons)


@pytest.mark.data
def test_rs13_baseline_bridge_is_rejected(access):
    h = _hist(access, "¿Cómo va mi cartera BP en Revenue contra plan?", intent="valor",
              metrics=["Revenue", "Revenue Plan", "Revenue B/(W) Plan"], perimeter={"block": "BP"})  # fmt: skip
    reasons = SC.check(FIX["RS-13"]["question"], plan_of("RS-13"), FIX["RS-13"]["answer_md"], access, h)
    assert any("desglose por" in r for r in reasons)


@pytest.mark.data
def test_ct25_baseline_five_zeros_are_rejected(access):
    h = _hist(
        access,
        "Missing Revenue por cartera",
        intent="composicion",
        metrics=["Missing Revenues"],
        group_by=["Portfolio"],
    )
    reasons = SC.check(FIX["CT-25"]["question"], plan_of("CT-25"), FIX["CT-25"]["answer_md"], access, h)
    assert any("a 0,00" in r for r in reasons)


@pytest.mark.data
@pytest.mark.parametrize("case", ["CG-29", "MM-19"])
def test_small_accounts_follow_up_planned_as_a_detail_is_rejected(access, case):
    h = _hist(
        access,
        "¿Cumple el plan en Revenue?",
        intent="valor",
        metrics=["Revenue", "Revenue Plan", "Revenue B/(W) Plan"],
    )
    reasons = SC.check(FIX[case]["question"], plan_of(case), "Revenue **1,00 k$**", access, h)
    assert any("pequeñas cuentas" in r for r in reasons)


def test_a_follow_up_that_swaps_the_metric_unprompted_is_rejected():
    from app.analysis.contracts import Plan

    p_prev = Plan(intent="valor", metrics=["Missing Revenues"]).model_dump()
    plan = Plan(intent="ranking_desviacion", metrics=["Revenue B/(W) Plan"], group_by=[CLIENT])
    reasons = SC.followup_reasons("¿y por cliente?", plan, [("Missing Revenue", "x", p_prev)])
    assert any("cambia de métrica" in r for r in reasons)
