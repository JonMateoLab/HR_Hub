"""P4 (bank baseline 2026-10-28): metric resolution. Composite metrics belong to every family they name (Revenue
incl. Missing Rev), a definition phrase («Sales entre Revenue») asks for no extra metrics, «del año en curso» is
Current FY Backlog, «cumplimiento del plan» is Revenue vs Plan %, BD sobre Revenue is BD% Rev, «en euros» is an honest
no-conversion answer; verifier (j) rejects the baseline answers that used another metric inside the family.

TRACE: REQ FR-11 (TDS §7); K-030; ADR-0025; bank baseline 2026-10-28 (P4)
"""

from __future__ import annotations

import pytest

from app.agents.consulta import catalog as C
from app.agents.consulta.v2 import guards as G
from app.agents.consulta.v2 import rules as R
from app.agents.consulta.v2 import semcheck as SC
from app.agents.consulta.v2.adapter import EngineDataAccess
from tests.consulta.v2_bank import FIX, ask_case, plan_of


def test_composite_metrics_belong_to_every_family_they_name():
    assert R.metric_families("Rev Total (Incl. Missing Rev)") == {"revenue", "missing"}
    assert R.metric_families("CCI% (incl. Missing Rev)") == {"margin", "missing"}
    assert R.metric_families("Missing Revenues") == {"missing"}
    assert (
        R.metric_family("Rev Total (Incl. Missing Rev)") == "revenue"
    )  # the base measure wins over the add-on
    assert R.metric_family("Rev GILC% (Missing Rev incl)") == "revenue"
    assert R.plan_families(["Current FY Backlog", "Revenue"]) == {"backlog", "revenue"}
    assert R.question_families("Revenue incluyendo Missing Rev") <= R.plan_families(
        ["Rev Total (Incl. Missing Rev)"]
    )


def test_a_definition_phrase_is_not_a_second_metric():
    assert G.requested_metrics("¿Cuál es el B2B total de SPP (Sales entre Revenue)?") == ["B2B"]
    assert G.requested_metrics("B2B (Sales / Revenue) por Sub-CG") == ["B2B"]
    assert len(G.requested_metrics("Revenue y CCI% por cluster")) == 2  # two real metrics still count


def test_baseline_ct02_plan_passes_the_requested_metrics_check():
    p = plan_of("CT-02")
    assert SC.requested_metric_reasons(FIX["CT-02"]["question"], p, "B2B **45,43 %**") == []
    assert SC.plan_reasons(FIX["CT-02"]["question"], p, False) == []


@pytest.mark.parametrize(
    ("q", "metrics", "want"),
    [
        ("backlog del año en curso por Sub-CG", ["Total Backlog"], ["Current FY Backlog"]),
        ("backlog del próximo año", ["Total Backlog"], ["Next FY Backlog"]),
        ("backlog total de CGS", ["Total Backlog"], ["Total Backlog"]),
        ("Business Development por Sub-CG sobre Revenue", ["Business Development", "Revenue"], ["BD% Rev"]),
        (
            "Cumplimiento del plan por MM-Cluster",
            ["CCI% B/(W) Plan"],
            ["Revenue vs Plan %", "Revenue B/(W) Plan"],
        ),
        ("cumplimiento del plan de Sales", ["Sales"], ["Sales vs Plan %", "Sales B/(W) Plan"]),
        ("¿Qué margen tiene Industrial Equipment?", ["Contract CI"], ["CCI%"]),
        ("cuanto cci tiene grifols??", ["Contract CI"], ["Contract CI", "CCI%"]),
        ("Contract CI de SPP", ["Contract CI"], ["Contract CI"]),
        ("margen en k$ de LS", ["Contract CI"], ["Contract CI"]),
    ],
)
def test_fix_metrics(q, metrics, want):
    assert R.fix_metrics(q, metrics) == want


def test_euros_request_is_detected_only_without_a_local_currency_cue():
    assert R.wants_euros("Dame el Revenue de SPP en euros")
    assert not R.wants_euros("Revenue Restated y Prior Year totales de SPP")
    assert not R.wants_euros("Revenue frente al año pasado en k€")  # a LFY move is k€ by definition


def test_derived_plan_attainment_metric():
    assert C.resolve_metric("revenue vs plan %").unit == "ratio"
    assert (
        C.derived_value("Revenue vs Plan %", {"Revenue B/(W) Plan": -50.0, "Revenue Plan": 1000.0}) == -0.05
    )
    assert C.derived_value("Revenue vs Plan %", {"Revenue B/(W) Plan": 5.0, "Revenue Plan": 0.0}) is None


# ---------------------------------------------------------------- verifier (j): the baseline answers are rejected
@pytest.mark.parametrize(
    ("case", "needle"),
    [
        ("CL-17", "Current FY Backlog"),
        ("CG-20", "Total Backlog"),
        ("CT-17", "BD% Rev"),
        ("MM-06", "cumplimiento del plan"),
        ("AD-14", "no hay conversión"),
        ("MT-23", "ratio CCI%"),
    ],
)
def test_baseline_metric_identity_errors_are_rejected(case, needle):
    f = FIX[case]
    plan = plan_of(case)
    reasons = SC.identity_reasons(f["question"], plan, f["answer_md"])
    assert any(needle in r for r in reasons), (case, reasons)


@pytest.mark.parametrize("case", ["CL-17", "CG-20", "CT-17", "MM-06", "AD-14"])
def test_the_fixed_answers_pass_identity(case):
    from app.agents.consulta.v2.planner import validate_plan

    class _D:
        load_id, period_label = "x", "Sep FY27"

        def period_tokens(self):
            return {"sep", "fy27", "q1"}

        def canonical_filters(self, f):
            return f

    plan = validate_plan(FIX[case]["plan"], FIX[case]["question"], _D())
    ok = "No hago conversión de moneda" if case == "AD-14" else ""
    assert SC.identity_reasons(FIX[case]["question"], plan, ok) == []


# ---------------------------------------------------------------- engine-backed
@pytest.fixture(scope="module")
def access(real_tools):
    return EngineDataAccess(real_tools)


@pytest.mark.data
@pytest.mark.parametrize(
    ("case", "must"),
    [
        ("CT-02", ["45,43 %"]),
        ("CT-09", ["69.744,93 k$"]),
        ("CT-10", ["31,82 %"]),
        ("CL-17", ["Current FY Backlog", "448.714,81 k$"]),
        ("CG-20", ["1.098.223,89 k$", "6,55 meses", "448.714,81 k$"]),
        ("MM-06", ["Revenue vs Plan %", "−4,34 %", "−732,31 k$"]),
        ("CT-17", ["BD% Rev", "5,05 %"]),
    ],
)
def test_the_bank_questions_are_answered_with_the_right_metric_and_verified(access, tmp_path, case, must):
    res, _ = ask_case(case, access, tmp_path)
    assert res.verified, res.meta["reasons"]
    for m in must:
        assert m in res.answer_md, (case, m, res.answer_md[:300])


@pytest.mark.data
def test_cl17_does_not_answer_with_total_backlog(access, tmp_path):
    res, _ = ask_case("CL-17", access, tmp_path)
    assert "1.098.223,89" not in res.answer_md and "Total Backlog" not in res.answer_md


@pytest.mark.data
def test_ad14_in_euros_explains_there_is_no_conversion_and_gives_each_figure_in_its_currency(
    access, tmp_path
):
    res, cli = ask_case("AD-14", access, tmp_path)
    assert res.verified, res.meta["reasons"] and cli.calls == [
        "planner"
    ]  # deterministic text: no writer call
    assert "No hago conversión de moneda" in res.answer_md and "68.491,32 k$" in res.answer_md
    assert "68.408,02 k€" in res.answer_md and "Restated" in res.answer_md


@pytest.mark.data
def test_ad20_bare_cci_shows_the_amount_and_the_rate(access, tmp_path):
    from tests.consulta.v2_bank import ask

    res, _ = ask(
        "cuanto cci tiene grifols??",
        access,
        tmp_path,
        {
            "intent": "valor",
            "metrics": ["CCI%"],
            "perimeter": {"filters": {"Master Client Level 1 Name": "Grifols"}},
        },
    )
    assert res.verified, res.meta["reasons"]
    assert res.meta["plan"]["metrics"] == ["CCI%", "Contract CI"] or set(res.meta["plan"]["metrics"]) >= {
        "CCI%",
        "Contract CI",
    }
    assert "26,93 %" in res.answer_md and "94,00 k$" in res.answer_md
