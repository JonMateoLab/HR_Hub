"""P5 (bank baseline 2026-10-28): «por qué» answers explain the gap (small accounts first, groups, rest: the parts add
up) and compositions / comparisons name every group. The writer's truncations fall back to the engine's own
sentences; verifier (k) rejects the baseline answers.

TRACE: REQ FR-11 (TDS §7); K-074; ADR-0018, ADR-0025; bank baseline 2026-10-28 (P5)
"""

from __future__ import annotations

import re

import pytest

from app.agents.consulta.v2 import rules as R
from app.agents.consulta.v2 import semcheck as SC
from app.agents.consulta.v2.adapter import EngineDataAccess
from app.analysis.analyzer import analyze
from app.analysis.requester import gather
from tests.consulta.v2_bank import FIX, ask, ask_case, plan_of


@pytest.mark.parametrize(
    "q",
    [
        "¿Por qué estamos por debajo del plan de Revenue?",
        "¿Por qué los Top Clients están por debajo del plan?",
        "¿Por qué Transportation se desvía del plan?",
        "¿Qué explica la caída de Revenue en LS frente al plan?",
        "¿Por qué Mid Market no llega al plan?",
    ],
)
def test_why_gap_questions_are_explanations(q):
    assert R.is_why_gap_question(q)
    assert R.conditions(q) == []  # «por debajo del plan» inside a why is not a threshold to count


@pytest.mark.parametrize(
    "q", ["¿Cuántos clientes están por debajo del plan?", "Revenue por Sub-CG", "¿Por qué?"]
)
def test_other_questions_are_not_why_gap(q):
    assert not R.is_why_gap_question(q)


@pytest.fixture(scope="module")
def access(real_tools):
    return EngineDataAccess(real_tools)


def _num(display: str) -> float:
    return float(display.replace("−", "-").replace(".", "").replace(",", ".").replace(" k$", ""))


@pytest.mark.data
def test_cg10_why_below_plan_states_the_small_accounts_share_and_reconciles(access, tmp_path):
    res, cli = ask_case("CG-10", access, tmp_path)
    assert res.verified, res.meta["reasons"]
    assert res.meta["plan"]["intent"] == "puente_desviacion" and res.meta["plan"]["condition"] is None
    md = res.answer_md
    assert (
        "94,41 %" in md and "−5.072,19 k$" in md and "−300,09 k$" in md
    )  # share, small accounts, performance
    assert "93 de 430" not in md
    m = re.search(r"suman (−?[\d.,]+ k\$) y el resto de grupos (−?[\d.,]+ k\$)", md)
    assert m, md
    small, total = -5072.19, -5372.28
    assert round(_num(m.group(1)) + _num(m.group(2)) + small, 2) == total  # drivers + rest + small = the gap


@pytest.mark.data
def test_cg10_baseline_client_list_is_rejected_and_a_bridge_without_the_split_too(access):
    f = FIX["CG-10"]
    reasons = SC.check(f["question"], plan_of("CG-10"), f["answer_md"], access, None)
    assert any("«por qué»" in r for r in reasons)
    plan = plan_of("CG-10").model_copy(
        update={"intent": "puente_desviacion", "metrics": ["Revenue"], "group_by": None, "condition": None}
    )
    g = gather(plan, access)
    findings = analyze(g)
    bad = "Revenue cerró **−5.372,28 k$** frente al plan. Entre los grupos pesa CGS."
    out = SC.reconciliation_reasons(plan, bad, findings, g.book.evidence())
    assert any("pequeñas cuentas" in r for r in out) and any("94,41 %" in r for r in out)
    good = " ".join(x.text_hint for x in findings)
    assert SC.reconciliation_reasons(plan, good, findings, g.book.evidence()) == []


@pytest.mark.data
def test_cl19_margin_drop_names_the_clients_by_cci_vs_plan(access, tmp_path):
    res, _ = ask_case("CL-19", access, tmp_path)
    assert res.verified, res.meta["reasons"]
    assert res.meta["plan"]["metrics"] == ["CCI%"]
    assert "DIAGEO PLC −48,98 pp" in res.answer_md and "no desglosa" not in res.answer_md
    assert (
        "Los clientes que más pesan en Revenue" not in res.answer_md
    )  # a margin question is not answered with Revenue


@pytest.mark.data
@pytest.mark.parametrize(
    ("case", "labels"),
    [
        (
            "CG-13",
            [
                "Top Client",
                "CGS",
                "LS",
                "TRV",
                "RTL",
                "I&S",
                "IE",
                "MOBILITY",
                "PORTUGAL",
                "A&D",
                "AUTO SUPP",
                "Pequeñas cuentas",
            ],
        ),
        (
            "CL-08",
            [
                "Top Client",
                "International Delivery",
                "Consumer",
                "Pharma",
                "Transportation",
                "Grocery",
                "MedTech",
                "Defense",
                "Eng. Serv. & Log",
            ],
        ),
        ("CT-23", ["TECHNOLOGY SERVICES", "STRATEGY & CONSULTING", "OPERATIONS"]),
    ],
)
def test_compositions_and_comparisons_name_every_group(access, tmp_path, case, labels):
    res, _ = ask_case(case, access, tmp_path)
    assert res.verified, res.meta["reasons"]
    for lab in labels:
        assert lab in res.answer_md, (case, lab)
    assert "El resto" not in res.answer_md and "no se calculan cuotas" not in res.answer_md


@pytest.mark.data
def test_ct23_shares_are_shown_when_the_only_other_group_is_a_blank_bucket(access, tmp_path):
    res, _ = ask_case("CT-23", access, tmp_path)
    assert "76,68 %" in res.answer_md and "23.859,85 k$" in res.answer_md


@pytest.mark.data
@pytest.mark.parametrize("case", ["CG-13", "CL-08", "CT-23"])
def test_truncated_baseline_answers_are_rejected_by_coverage(access, case):
    f = FIX[case]
    plan = plan_of(case)
    findings = analyze(gather(plan, access))
    reasons = SC.coverage_reasons(plan, f["answer_md"], [], findings)
    assert reasons and "no nombra" in reasons[0], (case, reasons)


@pytest.mark.data
def test_a_writer_that_skips_the_small_accounts_falls_back_to_the_engine_sentences(access, tmp_path):
    lazy = lambda _u: "Revenue está por debajo del plan sobre todo por CGS y LS."  # noqa: E731
    res, cli = ask(FIX["CG-10"]["question"], access, tmp_path, FIX["CG-10"]["plan"], writer=lazy)
    assert (
        res.verified and res.meta["writer_fallback"] is True and cli.calls == ["planner", "writer", "writer"]
    )
    assert "94,41 %" in res.answer_md and "−5.072,19 k$" in res.answer_md
    assert any("pequeñas cuentas" in r for r in res.meta["writer_rejected"])


@pytest.mark.data
@pytest.mark.parametrize("case", ["CG-13", "CL-08", "CT-23"])
def test_listings_are_the_engine_sentence_with_no_writer_call(access, tmp_path, case):
    res, cli = ask_case(case, access, tmp_path)
    assert cli.calls == ["planner"] and res.meta["skipped_llm"] == ["writer"]
