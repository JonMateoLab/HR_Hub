"""Round 4, P2 and P3 (qset 2026-10-28): the verifier hid useful answers and multi-metric / multi-year answers dropped a
part. Each test is the real failing turn, with the plan the Haiku planner produced then.

TRACE: REQ FR-11, FR-13 (TDS §7, §12); ADR-0025; qset TRIAGE P2/P3 (S048 S057 S212 S314 S328 S165 S341)
"""

from __future__ import annotations

import pytest

from app.agents.consulta.v2.adapter import EngineDataAccess
from tests.consulta.v2_bank import ask


@pytest.fixture(scope="module")
def access(real_tools):
    return EngineDataAccess(real_tools)


@pytest.mark.data
def test_s048_gilc_of_small_accounts_is_not_significant_and_never_the_figure(access, tmp_path):
    plan = {"intent": "valor", "metrics": ["Rev GILC%"], "perimeter": {"filters": {"Sub-CG": "0"}}}
    res, _ = ask("¿Cuál es el GILC de las pequeñas cuentas (Sub-CG 0)?", access, tmp_path, plan)
    assert res.verified, res.meta["reasons"]
    assert "no significativo" in res.answer_md.lower()
    assert "7.697" not in res.answer_md and "7.698" not in res.answer_md
    for c in res.components:
        assert "7.697" not in str(c) and "7697" not in str(c)
    assert res.meta["plan"]["perimeter"]["filters"] == {"Sub-CG": "0"}  # «0» is a Sub-CG label, never a client


@pytest.mark.data
def test_s057_best_cci_by_client_table_is_the_listed_material_rows(access, tmp_path):
    plan = {"intent": "comparacion", "metrics": ["CCI%"], "group_by": ["Master Client Level 1 Name"], "order": "desc", "perimeter": {"filters": {}}}
    res, _ = ask("¿Qué clientes tienen mejor CCI%?", access, tmp_path, plan)
    assert res.verified, res.meta["reasons"]
    assert "KONE CORPORATION 72,46 %" in res.answer_md and "SOLERA" not in res.answer_md
    table = next(c for c in res.components if c["type"] == "table")
    assert [r["label"] for r in table["rows"]][:2] == ["KONE CORPORATION", "LIPIDOS SANTIGA HUELVA, SL"]
    assert table["rows_total"] == 115 and "Se listan 20 de 115 grupos" in res.answer_md
    assert all(abs(r["values"]["CCI%"]["value"]) <= 100 for r in table["rows"])


@pytest.mark.data
def test_s212_pair_with_two_metrics_shows_both_metrics_for_both_sides(access, tmp_path):
    res, cli = ask("Airbus vs Amadeus: revenue y margen", access, tmp_path, None)
    assert res.verified, res.meta["reasons"]
    assert cli.calls == []
    for m in ("9.805,61 k$", "4.296,01 k$", "32,91 %", "36,46 %"):
        assert m in res.answer_md, (m, res.answer_md)


@pytest.mark.data
@pytest.mark.parametrize(
    "q,plan_metrics,must",
    [
        ("show me el backlog del current FY y el next FY", ["Next FY Backlog"], ["448.714,81 k$", "262.508,96 k$"]),
        ("¿Cuánto del backlog es del año en curso y cuánto del siguiente?", ["Current FY Backlog"], ["448.714,81 k$", "262.508,96 k$"]),
    ],
)
def test_current_and_next_fy_backlog_are_both_planned(access, tmp_path, q, plan_metrics, must):
    plan = {"intent": "valor", "metrics": plan_metrics, "perimeter": {"filters": {}}}
    res, _ = ask(q, access, tmp_path, plan)
    assert res.verified, res.meta["reasons"]
    assert set(res.meta["plan"]["metrics"]) >= {"Current FY Backlog", "Next FY Backlog"}
    for m in must:
        assert m in res.answer_md, (m, res.answer_md)
    assert "no hay dato" not in res.answer_md.lower()


@pytest.mark.data
def test_s341_total_and_current_backlog_of_mid_market(access, tmp_path):
    plan = {"intent": "valor", "metrics": ["Current FY Backlog"], "perimeter": {"filters": {"Segment": "MM-PRD"}}}
    res, _ = ask("backlog total de Mid Market y cuánto es del año en curso", access, tmp_path, plan)
    assert res.verified, res.meta["reasons"]
    assert set(res.meta["plan"]["metrics"]) >= {"Total Backlog", "Current FY Backlog"}
    assert "128.403,01 k$" in res.answer_md and "Sin fuente" not in res.answer_md


@pytest.mark.data
def test_s314_an_explicit_chart_request_is_drawn_even_with_more_than_12_groups(access, tmp_path):
    plan = {"intent": "comparacion", "metrics": ["Revenue", "Revenue Plan"], "group_by": ["Master Client Level 1 Name"],
            "perimeter": {"filters": {"Sub-CG": "Top Client"}}}  # fmt: skip
    res, _ = ask("grafica el revenue y el plan de revenue de Top Clients por cliente", access, tmp_path, plan)
    assert res.verified, res.meta["reasons"]
    kinds = [c["type"] for c in res.components]
    assert "chart" in kinds and len(kinds) <= 2
    assert "9.805,61 k$" in res.answer_md


@pytest.mark.parametrize("q,yes", [("grafica el revenue por cliente", True), ("gráfico de barras del Revenue", True), ("revenue por cliente", False), ("dame una tabla", False)])
def test_asks_for_chart(q, yes):
    from app.agents.consulta.v2.guards import asks_for_chart

    assert asks_for_chart(q) is yes


@pytest.mark.parametrize(
    "q,yes",
    [("CCI% del backlog de Pharma", True), ("¿cuál es el margen del backlog de LS?", True), ("backlog y CCI% de Pharma", False),
     ("CCI% de Pharma", False), ("backlog de Pharma", False)],
)
def test_asks_backlog_margin(q, yes):
    from app.agents.consulta.v2 import rules as R

    assert R.asks_backlog_margin(q) is yes


def test_s174_cci_of_the_backlog_is_declined_without_planner_or_figures(tmp_path):
    from app.agents.consulta.v2.deterministic import BACKLOG_MARGIN_MESSAGE
    from app.agents.consulta.v2.pipeline import answer_v2
    from tests.consulta.v2_bank import FakeCli  # noqa: F401

    res = answer_v2("CCI% del backlog de Pharma", {}, None, run=FakeCli(None), claude_bin="/bin/claude", data=object(),
                    work_dir=tmp_path, log_path=tmp_path / "l.jsonl")  # fmt: skip
    assert res.verified and res.answer_md == BACKLOG_MARGIN_MESSAGE
    assert "no es una métrica sobre el backlog" in res.answer_md and not res.components


@pytest.mark.data
def test_m29_sin_contar_pequenas_cuentas_after_a_client_ranking_is_the_same_ranking_and_says_so(access, tmp_path):
    from app.agents.consulta.v2.planner import validate_plan

    def h(q, raw):
        return (q, "x", validate_plan(raw, q, access).model_dump())

    hist = [h("¿cuáles son los 5 peores?", {"intent": "ranking_desviacion", "metrics": ["Revenue B/(W) Plan"],
            "group_by": ["Master Client Level 1 Name"], "n": 5, "order": "asc", "perimeter": {"filters": {}}})]  # fmt: skip
    res, cli = ask("¿y sin contar pequeñas cuentas?", access, tmp_path, None, hist)
    assert res.verified, res.meta["reasons"]
    for m in ("SONAE GROUP −706,60 k$", "INTERNATIONAL AIRLINES GROUP −706,34 k$"):
        assert m in res.answer_md, (m, res.answer_md)
    assert "pequeñas cuentas" in res.answer_md and cli.calls == []


@pytest.mark.parametrize("q,yes", [("TOW mix: Consulting vs Managed Services", True), ("reparto España vs Portugal en revenue", True),
                                   ("¿Cómo se distribuye el backlog?", False), ("revenue por cliente", False), ("cumplimiento del plan por cluster", False)])
def test_asks_shares(q, yes):
    from app.agents.consulta.v2 import rules as R

    assert R.asks_shares(q) is yes


@pytest.mark.data
@pytest.mark.parametrize(
    "q,group,must",
    [
        ("TOW mix: Consulting vs Managed Services", "Type of Work", ["Managed Services 34.713,13 k$ (50,68 %)", "Consulting 33.778,19 k$ (49,32 %)"]),
        ("reparto España vs Portugal en revenue", "Country/ Location", ["Spain 64.484,37 k$", "Portugal 4.006,95 k$ (5,85 %)"]),
    ],
)
def test_s092_s094_mix_and_reparto_are_compositions_with_shares(access, tmp_path, q, group, must):
    plan = {"intent": "comparacion", "metrics": ["Revenue", "Sales", "Contract CI"], "group_by": [group], "perimeter": {"filters": {}}}
    res, _ = ask(q, access, tmp_path, plan)
    assert res.verified, res.meta["reasons"]
    assert res.meta["plan"]["intent"] == "composicion" and res.meta["plan"]["metrics"] == ["Revenue"]
    for m in must:
        assert m in res.answer_md, (m, res.answer_md)


@pytest.mark.data
def test_s173_backlog_in_euros_is_the_k_dollar_figure_without_conversion(access, tmp_path):
    plan = {"intent": "sin_fuente", "topic": "backlog en euros", "metrics": []}
    res, cli = ask("backlog en euros", access, tmp_path, plan)
    assert res.verified, res.meta["reasons"]
    assert res.meta["plan"]["intent"] == "valor" and res.meta["plan"]["metrics"] == ["Total Backlog"]
    assert "k$" in res.answer_md and "No hago conversión" in res.answer_md and "Sin fuente" not in res.answer_md


@pytest.mark.data
def test_s092_mix_without_a_metric_is_revenue_whatever_the_planner_picked_first(access, tmp_path):
    plan = {"intent": "composicion", "metrics": ["Sales"], "group_by": ["Type of Work"], "perimeter": {"filters": {}}}
    res, _ = ask("TOW mix: Consulting vs Managed Services", access, tmp_path, plan)
    assert res.verified, res.meta["reasons"]
    assert res.meta["plan"]["metrics"] == ["Revenue"] and "50,68 %" in res.answer_md and "49,32 %" in res.answer_md


@pytest.mark.data
def test_s220_two_service_dimensions_are_a_pair_with_cci_levels(access, tmp_path):
    res, cli = ask("CCI% de Technology Services frente a Operations", access, tmp_path, None)
    assert res.verified, res.meta["reasons"]
    assert cli.calls == [] and "31,17 %" in res.answer_md and "23,46 %" in res.answer_md


@pytest.mark.data
def test_s213_pharma_vs_medtech_in_margin_without_plan_words_compares_the_cci_levels(access, tmp_path):
    res, cli = ask("Pharma comparado con MedTech en margen", access, tmp_path, None)
    assert res.verified, res.meta["reasons"]
    assert cli.calls == [] and "34,55 %" in res.answer_md


@pytest.mark.data
def test_s170_backlog_alone_is_total_backlog_whatever_the_planner_picked(access, tmp_path):
    plan = {"intent": "valor", "metrics": ["Current FY Backlog", "Revenue"], "perimeter": {"filters": {"Sub-CG": "LS"}}}
    res, _ = ask("backlog de LS y su Revenue", access, tmp_path, plan)
    assert res.verified, res.meta["reasons"]
    assert "68.982,09 k$" in res.answer_md and "9.321,82 k$" in res.answer_md


@pytest.mark.data
def test_s228_what_is_lfy_is_in_the_glossary():
    from app.agents.consulta.v2.glossary import glossary_answer

    a = glossary_answer("¿Qué es LFY?")
    assert a is not None and "año fiscal anterior" in a and "k€" in a
