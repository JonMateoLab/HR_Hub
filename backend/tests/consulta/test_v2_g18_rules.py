"""g18 (independent evaluation 2026-10-28): LFY reading, thresholds / counts, action questions, materiality,
causas and acciones findings. Synthetic data only.

TRACE: REQ FR-11 (TDS §7); ADR-0025; independent evaluation g18
"""

from __future__ import annotations

import pytest

from app.agents.consulta.v2 import rules as R
from app.agents.consulta.v2.followup import _LFY_FU, _WHY
from app.analysis.analyzer import analyze
from app.analysis.contracts import AggregateRequest, AggregateResult, AggregateRow, Condition, Plan
from app.analysis.materiality import aux_for, base_columns
from app.analysis.requester import request_for
from tests.analysis.conftest import gathered

Q03 = "¿Cuáles son los tres clientes con más desviación respecto al año pasado?"


def test_lfy_on_clients_is_revenue_k_eur_not_cci_pp():
    fix = R.fix_lfy(Q03, "ranking_desviacion", ["CCI% B/(W) LFY"], ["Master Client Level 1 Name"], "asc", 3)
    assert fix is not None
    assert fix.metrics == ["Revenue B/(W) LFY", "Rev GILC%"] and fix.order == "abs" and fix.n == 3


def test_lfy_with_margin_named_keeps_cci_and_sales_words_pick_sales():
    assert (
        R.fix_lfy(
            "CCI% de los clientes respecto al año pasado",
            "ranking_desviacion",
            ["CCI% B/(W) LFY"],
            None,
            "asc",
            3,
        )
        is None
    )
    fix = R.fix_lfy("Sales de Top Client frente al año pasado", "valor", ["Sales"], None, None, None)
    assert fix and fix.metrics[:3] == ["Sales Restated", "Sales Prior Year", "Sales B/(W) LFY"]


@pytest.mark.parametrize(
    "q,order",
    [("¿Qué Top Client ha caído más respecto al año pasado?", "asc"),
     ("¿Qué industria crece más frente al año pasado?", "desc"),
     (Q03, "abs")],
)  # fmt: skip
def test_lfy_order(q, order):
    assert R.lfy_order(q) == order


@pytest.mark.parametrize(
    "q", ["¿y el año pasado?", "y frente al año pasado", "¿Y vs LFY?", "compáralo con el año pasado"]
)
def test_lfy_follow_up_forms(q):
    assert _LFY_FU.match(q)


@pytest.mark.parametrize("q", ["¿Cómo fue el año pasado?", "¿Cuánto Revenue hubo el año pasado?"])
def test_standalone_last_year_is_not_a_follow_up(q):
    assert not _LFY_FU.match(q)


def test_why_follow_up_forms():
    assert (
        _WHY.match("¿por qué?")
        and _WHY.match("¿Por qué se desvía del plan el peor?")
        and _WHY.match("¿y por qué?")
    )
    assert not _WHY.match("¿Cuánto Revenue tiene LS?")


@pytest.mark.parametrize(
    "q",
    ["¿Qué debería hacer esta semana en mi cartera NS?", "¿Qué tengo pendiente?", "¿Qué priorizo hoy?",
     "¿por dónde empiezo?", "¿Qué acciones tengo?"],
)  # fmt: skip
def test_action_questions(q):
    assert R.is_action_question(q)


def test_non_action_questions():
    assert not R.is_action_question("¿Qué explica la desviación de Revenue vs plan?")


def test_b2b_threshold_as_ratio_and_percent():
    c = R.parse_condition("¿Qué cuentas Top Client tienen un B2B por debajo de 0,5?")
    assert c == Condition(metric="B2B", op="<", value=0.5, count=False)
    assert R.parse_condition("clientes con B2B por debajo del 50 %").value == 0.5
    assert R.parse_condition("clientes con B2B por debajo de 50").value == 0.5
    assert R.parse_condition("B2B por encima de 0,8").op == ">"


def test_count_under_plan():
    c = R.parse_condition("¿Cuántos clientes de Mid Market están por debajo del plan de Sales?")
    assert c == Condition(metric="Sales B/(W) Plan", op="<", value=0.0, count=True)
    assert (
        R.parse_condition("¿Cuántos clientes por debajo del plan de Revenue?").metric == "Revenue B/(W) Plan"
    )
    assert R.parse_condition("¿Qué Sub-CG tiene mayor CCI%?") is None


def test_backlog_months_question():
    assert R.wants_backlog_months("¿Cuántos meses de backlog tenemos en Top Client?")
    assert not R.wants_backlog_months("¿Qué backlog tenemos por Sub-CG?")


def test_metric_families():
    assert R.question_families("¿Cuál es el B2B total (Sales entre Revenue)?") == {"b2b", "sales", "revenue"}
    assert R.plan_families(["CCI% B/(W) LFY"]) == {"margin"} and R.plan_families(["Rev GILC%"]) == {"revenue"}


# ---------------------------------------------------------------- materiality
def test_bases_of_ratio_metrics_come_from_the_kpi_pairs():
    assert base_columns("B2B") == ["Revenue"]
    assert set(base_columns("CCI% B/(W) LFY")) == {"Revenue", "Revenue Prior Year"}
    assert set(base_columns("Rev GILC%")) == {"Revenue Prior Year", "Revenue Restated"}
    assert base_columns("Revenue B/(W) LFY") == [] and base_columns("Revenue") == []


def test_ratio_ranking_asks_for_every_group_and_its_bases():
    plan = Plan(
        intent="ranking_desviacion", metrics=["CCI% B/(W) LFY"], group_by=["Master Client Level 1 Name"], n=3
    )
    req = request_for(plan)
    assert req.limit is None and set(req.aux) == set(aux_for(["CCI% B/(W) LFY"]))
    assert (
        request_for(plan.model_copy(update={"metrics": ["Revenue B/(W) Plan"]})).limit == 6
    )  # unchanged: n + buffer


def _client_result(metric, rows, aux, order="asc", unit="pp"):
    req = AggregateRequest(metrics=[metric], group_by=["Master Client Level 1 Name"], order=order, aux=aux)
    allm = [metric, *aux]
    return AggregateResult(
        request=req, request_hash=req.hash(), load_id="L1", period="Sep FY27",
        units={metric: unit, **dict.fromkeys(aux, "k$")}, total=dict.fromkeys(allm, 0.0),
        rows=[AggregateRow(group={"Master Client Level 1 Name": c}, values=v) for c, v in rows],
        rows_total=len(rows), row_count=9,
    )  # fmt: skip


def test_tiny_bases_never_enter_a_ratio_ranking():
    rows = [
        ("TINY", {"CCI% B/(W) LFY": -27346.7, "Revenue": 0.01, "Revenue Prior Year": 0.0}),
        ("BIG", {"CCI% B/(W) LFY": -0.05, "Revenue": 900.0, "Revenue Prior Year": 800.0}),
        ("MID", {"CCI% B/(W) LFY": -0.02, "Revenue": 400.0, "Revenue Prior Year": 300.0}),
    ]
    res = _client_result("CCI% B/(W) LFY", rows, ["Revenue", "Revenue Prior Year"])
    g = gathered(Plan(intent="ranking_desviacion", metrics=["CCI% B/(W) LFY"], n=3, order="asc"), res)
    f = analyze(g)[0]
    assert "TINY" not in f.text_hint and "BIG" in f.text_hint and "materialidad" in f.text_hint


def test_abs_ranking_orders_by_magnitude_and_says_direction():
    rows = [("A", {"Revenue B/(W) LFY": 10.0}), ("B", {"Revenue B/(W) LFY": -300.0}), ("C", {"Revenue B/(W) LFY": 200.0}),
            ("D", {"Revenue B/(W) LFY": -5.0})]  # fmt: skip
    res = _client_result("Revenue B/(W) LFY", rows, [], order="desc", unit="k€")
    g = gathered(Plan(intent="ranking_desviacion", metrics=["Revenue B/(W) LFY"], n=3, order="abs"), res)
    t = analyze(g)[0].text_hint
    assert t.index("B −300,00") < t.index("C 200,00") < t.index("A 10,00") and "(baja)" in t and "(sube)" in t


def test_condition_lists_every_group_that_meets_it():
    rows = [("P", {"B2B": 0.1, "Revenue": 200.0}), ("Q", {"B2B": 0.4, "Revenue": 300.0}), ("R", {"B2B": 0.9, "Revenue": 100.0}),
            ("S", {"B2B": 0.0, "Revenue": 10.0})]  # fmt: skip
    res = _client_result("B2B", rows, ["Revenue"], unit="ratio")
    plan = Plan(
        intent="ranking_desviacion",
        metrics=["B2B"],
        order="asc",
        condition=Condition(metric="B2B", op="<", value=0.5),
    )
    f = analyze(gathered(plan, res))[0]
    assert f.data["matched"] == ["P", "Q"] and f.data["matched_count"] == 2 and f.data["pool_count"] == 3
    assert f.text_hint.startswith("2 de 3 clientes están por debajo de 50,00 % en B2B")


def test_abs_order_only_on_explicit_wording():
    assert R.wants_abs("los que más suben y bajan") and not R.wants_abs(
        "Dime los 5 clientes que más se alejan del plan"
    )
