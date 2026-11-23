"""P1 (bank baseline 2026-10-28): false «el paquete no trae X» on counts, thresholds and per-client backlog months.
`parse_condition` reads k$ thresholds / «al plan» / «positivo», a count answers with the engine's set, backlog months
exist per group, compound conditions are v3, and the verifier rejects the capability denials the baseline accepted.

TRACE: REQ FR-11 (TDS §7); ADR-0025, ADR-0038; bank baseline 2026-10-28 (P1)
"""

from __future__ import annotations

import pytest

from app.agents.consulta.v2 import rules as R
from app.agents.consulta.v2 import semcheck as SC
from app.agents.consulta.v2.adapter import EngineDataAccess
from app.analysis.contracts import AggregateRequest, Condition
from tests.consulta.v2_bank import FIX, ask_case, plan_of

CASES = [
    (
        "¿Cuántas cuentas tienen Revenue positivo en SPP?",
        Condition(metric="Revenue", op=">", value=0.0, count=True),
    ),
    (
        "¿Cuántos clientes tienen Missing Revenue?",
        Condition(metric="Missing Revenues", op=">", value=0.0, count=True),
    ),
    (
        "¿Cuántos clientes MM no llegan al plan de Revenue?",
        Condition(metric="Revenue B/(W) Plan", op="<", value=0.0, count=True),
    ),
    (
        "¿Cuántos clientes de la cola larga (menos de 100 k$ de Revenue) hay en MM?",
        Condition(metric="Revenue", op="<", value=100.0, count=True),
    ),
    ("Revenue < 100 k$ por cliente", Condition(metric="Revenue", op="<", value=100.0)),
    ("Clientes con Missing Rev superior a 100 k$", Condition(metric="Missing Revenues", op=">", value=100.0)),
    (
        "¿Cuántos clientes con más de 1.000 k$ de Revenue?",
        Condition(metric="Revenue", op=">", value=1000.0, count=True),
    ),
    ("¿Cuántos clientes tienen margen negativo?", Condition(metric="CCI%", op="<", value=0.0, count=True)),
    (
        "¿Cuántos clientes superan el plan de Sales?",
        Condition(metric="Sales B/(W) Plan", op=">", value=0.0, count=True),
    ),
    (
        "¿Cuántos clientes por debajo del plan de CCI%?",
        Condition(metric="CCI% B/(W) Plan", op="<", value=0.0, count=True),
    ),
    (
        "Cuentas Top Client con menos de 6 meses de backlog",
        Condition(metric="Backlog Months", op="<", value=6.0),
    ),
    ("MM-Clusters con B2B por debajo de 0,8", Condition(metric="B2B", op="<", value=0.8)),
]


@pytest.mark.parametrize(("q", "cond"), CASES)
def test_parse_condition_reads_the_threshold_in_engine_units(q, cond):
    assert R.parse_condition(q) == cond


@pytest.mark.parametrize(
    "q",
    [
        "¿Cuántos meses de backlog tiene AIRBUS?",  # a value, not a count
        "los 5 clientes con más de 3 oportunidades",
        "¿qué clientes representan más de 50 % del Revenue?",  # a share of an additive metric is not a row threshold
        "¿Cómo va el Revenue?",
    ],
)
def test_no_condition_where_there_is_none(q):
    assert R.parse_condition(q) is None


def test_compound_condition_is_detected_for_v3():
    q = FIX["TC-23"]["question"]
    assert R.is_compound_condition(q) and R.parse_condition(q) is None
    assert not R.is_compound_condition("¿Qué clientes tienen B2B por debajo de 0,5?")


def test_compound_question_gets_an_honest_answer_without_any_llm_call(synthetic_state, tmp_path):
    from app.agents.consulta.session import SessionRecorder
    from app.agents.consulta.tools import ConsultaTools

    data = EngineDataAccess(ConsultaTools(synthetic_state, SessionRecorder(log_path=tmp_path / "x.jsonl")))
    res, cli = ask_case("TC-23", data, tmp_path)
    assert cli.calls == [] and "una condición por consulta" in res.answer_md and "B2B" in res.answer_md
    assert "no trae" not in res.answer_md


def test_per_group_backlog_months_in_the_catalog():
    from app.agents.consulta import catalog as C

    m = C.resolve_metric("backlog months")
    assert (m.key, m.unit, m.kind) == ("Backlog Months", "meses", "derived")
    assert C.derived_value("Backlog Months", {"Current FY Backlog": 600.0, "Revenue": 100.0}) == 6.0
    assert C.derived_value("Backlog Months", {"Current FY Backlog": 600.0, "Revenue": 0.0}) is None


# ---------------------------------------------------------------- the baseline answers are now rejected (verifier g)
@pytest.mark.parametrize("case", ["CT-11", "CT-14", "MM-04", "MM-10", "RS-18", "TC-08", "MT-23", "CL-19"])
def test_capability_denials_of_the_baseline_are_rejected(case):
    assert FIX[case]["verified_then"] is True
    reasons = SC.denial_reasons(FIX[case]["question"], plan_of(case), FIX[case]["answer_md"])
    assert reasons and "no trae algo que el motor sí calcula" in reasons[0]


def test_a_legitimate_decline_is_not_rejected():
    plan = plan_of("CT-14")
    assert not SC.denial_reasons(
        "¿Y el pipeline?", plan, "Sin fuente: este extracto no incluye el pipeline de oportunidades."
    )
    assert not SC.denial_reasons("x", plan, "El nombre del responsable no está en los datos.")
    assert not SC.denial_reasons("x", plan, "Hay 14 clientes con Missing Revenues, el mayor es AIRBUS.")


# ---------------------------------------------------------------- engine-backed (real Sep FY27 load)
@pytest.fixture(scope="module")
def access(real_tools):
    return EngineDataAccess(real_tools)


def _count(access, metric, op, value, filters=None):
    res = access.aggregate(
        AggregateRequest(metrics=[metric], filters=filters or {}, group_by=["Master Client Level 1 Name"])
    )
    rows = [r for r in res.rows if (r.group["Master Client Level 1 Name"] or "").casefold() != "not assigned"]
    # accounts at 0,00 k$ have no activity to be «below X» (the long tail); «positive» is just > 0
    money = metric in ("Revenue", "Missing Revenues") and op in ("<", "<=")
    return sum(
        1
        for r in rows
        if r.values.get(metric) is not None
        and R.meets(op, r.values[metric], value)
        and (not money or abs(r.values[metric]) >= 0.005)
    )


@pytest.mark.data
@pytest.mark.parametrize(
    ("case", "metric", "op", "value", "filters"),
    [
        ("CT-11", "Revenue", ">", 0.0, None),
        ("CT-14", "Missing Revenues", ">", 0.0, None),
        ("MM-04", "Revenue B/(W) Plan", "<", 0.0, {"Segment": "MM-PRD"}),
        ("MM-10", "Revenue", "<", 100.0, {"Segment": "MM-PRD"}),
    ],
)
def test_counts_state_the_engine_number_and_list_the_set(access, tmp_path, case, metric, op, value, filters):
    n = _count(access, metric, op, value, filters)
    res, cli = ask_case(case, access, tmp_path)
    assert res.verified, res.meta["reasons"]
    assert cli.calls == ["planner"]  # the engine's sentence is the answer: no writer call
    assert f"{n:,}".replace(",", ".") in res.answer_md.split(" de ")[0], (n, res.answer_md[:120])
    assert "no trae" not in res.answer_md and ("Not Assigned" in res.answer_md or filters is not None)


@pytest.mark.data
def test_backlog_months_per_client_in_a_responsable_block(access, tmp_path):
    res, cli = ask_case("RS-18", access, tmp_path)
    assert res.verified, res.meta["reasons"]
    assert "INDRA" in res.answer_md and "NAVANTIA" in res.answer_md and "3,48 meses" in res.answer_md
    assert "no trae" not in res.answer_md
    assert res.meta["plan"]["condition"]["metric"] == "Backlog Months"


@pytest.mark.data
def test_backlog_months_for_top_client_accounts(access, tmp_path):
    res, _ = ask_case("TC-08", access, tmp_path)
    assert res.verified, res.meta["reasons"]
    for name in ("FCC", "SONAE", "INDITEX"):
        assert name in res.answer_md, name


@pytest.mark.data
def test_mm_cluster_threshold_is_listed_completely_without_a_repair(access, tmp_path):
    res, cli = ask_case("MM-23", access, tmp_path)
    assert res.verified, res.meta["reasons"]
    assert cli.calls == ["planner"] and "B2B" in res.answer_md


@pytest.mark.data
def test_condition_verifier_still_rejects_a_list_that_drops_members(access):
    plan = plan_of("CT-14")
    cplan = plan.model_copy(
        update={"condition": Condition(metric="Missing Revenues", op=">", value=0.0, count=True)}
    )
    reasons = SC.completeness_reasons(
        "¿Cuántos clientes tienen Missing Revenue?", cplan, "Hay 14 clientes: AIRBUS.", access
    )
    assert any("omite" in r for r in reasons)
