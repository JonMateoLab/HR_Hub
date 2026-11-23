"""P3 (bank baseline 2026-10-28): the perimeter is never invented. «top 3 cleintes» is a top-n of clients, not the
Sub-CG «Top Client»; Cluster vs MM-Cluster follows the label and the words (Mid Market / MM); «Spain frente a Portugal»
is Country/ Location; verifier (i) rejects a filter that neither the question nor the conversation explains.

TRACE: REQ FR-11 (TDS §7); K-058, K-059; ADR-0025; bank baseline 2026-10-28 (P3)
"""

from __future__ import annotations

import pytest

from app.agents.consulta.v2 import perimeter as P
from app.agents.consulta.v2 import rules as R
from app.agents.consulta.v2 import semcheck as SC
from app.agents.consulta.v2.adapter import EngineDataAccess
from app.agents.consulta.v2.followup import countries_in, resolve_direct, resolve_follow_up
from app.analysis.contracts import Plan
from tests.consulta.test_v2_bank_p2_followups import _hist
from tests.consulta.v2_bank import FIX, ask, ask_case, plan_of


def test_typos_are_folded_before_the_planner_reads_them():
    assert R.fold_typos("top 3 cleintes por reveneu vs plna") == "top 3 clientes por revenue vs plan"
    assert R.fold_typos("¿Cuántos clinetes tiene Grifols?") == "¿Cuántos clientes tiene Grifols?"
    assert R.fold_typos("la planta tiene plana") == "la planta tiene plana"  # real words stay
    assert R.fold_typos("cuanto cci tiene grifols??") == "cuanto cci tiene grifols??"


@pytest.mark.parametrize(
    "q",
    [
        "Top Clients: Revenue contra plan",
        "cuentas Top Client con menos de 6 meses",
        "la cuenta SONAE de Top Client",
    ],
)
def test_top_client_is_named_only_by_the_proper_noun(q):
    assert P.TOP_CLIENT_WORDS.search(q)


@pytest.mark.parametrize(
    "q", ["top 3 clientes por revenue vs plan", "los top 5 clientes", "dame el top 10 de cuentas"]
)
def test_top_n_of_clients_is_not_the_sub_cg(q):
    assert not P.TOP_CLIENT_WORDS.search(q)


class _Values:
    """Dimension labels of the real close (measured on Sep FY27), as DataAccess.dimension_values returns them."""

    VALUES = {
        "Cluster": ["Pharma", "Transportation", "Consumer", "Top Client"],
        "MM-Cluster": ["Transportation", "Consumer", "PRD-Portugal", "Life Sciences"],
    }

    def dimension_values(self, dim, limit=40):
        return self.VALUES[dim]


def test_top_client_filter_without_the_words_is_dropped_but_a_carried_one_stays():
    f = {"Sub-CG": "Top Client"}
    assert P.repair_perimeter(f, "top 3 clientes por Revenue vs plan", None) == {}
    assert P.repair_perimeter(f, "¿y por cliente?", {"Sub-CG": "Top Client"}) == f
    assert P.repair_perimeter(f, "Top Clients vs plan", None) == f
    assert P.repair_perimeter({"Sub-CG": "LS"}, "top 3 clientes de LS", None) == {"Sub-CG": "LS"}


def test_label_in_both_hierarchies_prefers_cluster_unless_mid_market_is_said():
    f = {"MM-Cluster": "Transportation", "Segment": "MM-PRD"}
    assert P.repair_perimeter(f, "¿Por qué Transportation se desvía del plan?", None, _Values()) == {
        "Cluster": "Transportation"
    }
    assert P.repair_perimeter(f, "¿Por qué Transportation de Mid Market se desvía?", None, _Values()) == f
    assert (
        P.repair_perimeter(f, "¿y Transportation?", {"Segment": "MM-PRD"}, _Values()) == f
    )  # the conversation is MM


def test_label_that_exists_only_in_mid_market_keeps_the_hierarchy_that_has_it():
    out = P.repair_perimeter({"MM-Cluster": "PRD-Portugal"}, "revenue de PRD-Portugal", None, _Values())
    assert out == {"MM-Cluster": "PRD-Portugal", "Segment": "MM-PRD"}


def test_cluster_inside_mid_market_is_mm_cluster_and_the_reverse():
    mm = {"Segment": "MM-PRD"}
    assert P.adapt_group_by(["Cluster"], mm, "¿y por cluster?", None) == ["MM-Cluster"]
    assert P.adapt_group_by(["Cluster"], {}, "por cluster", None) == ["Cluster"]
    assert P.adapt_group_by(["MM-Cluster"], {}, "por cluster", None) == ["Cluster"]
    assert P.adapt_group_by(["MM-Cluster"], mm, "por MM-Cluster", None) == ["MM-Cluster"]


def test_two_countries_are_detected_in_order():
    assert countries_in("Revenue de Spain frente a Portugal") == ["Spain", "Portugal"]
    assert countries_in("Portugal vs España") == ["Portugal", "Spain"]
    assert countries_in("Revenue de Portugal") == ["Portugal"]


# ---------------------------------------------------------------- engine-backed
@pytest.fixture(scope="module")
def access(real_tools):
    return EngineDataAccess(real_tools)


@pytest.mark.data
def test_ad19_top_3_clients_are_clients_of_the_whole_close(access, tmp_path):
    res, _ = ask_case("AD-19", access, tmp_path)
    assert res.verified, res.meta["reasons"]
    assert res.meta["plan"]["perimeter"]["filters"] == {}
    for must in (
        "SONAE GROUP −706,60 k$",
        "INTERNATIONAL AIRLINES GROUP −706,34 k$",
        "GRUPO FERRER INTERNA −514,96 k$",
    ):
        assert must in res.answer_md, must
    assert "Top Client" not in res.answer_md


@pytest.mark.data
def test_cl07_transportation_is_the_cluster_not_the_mid_market_one(access, tmp_path):
    res, _ = ask_case("CL-07", access, tmp_path)
    assert res.verified, res.meta["reasons"]
    assert res.meta["plan"]["perimeter"]["filters"] == {"Cluster": "Transportation"}
    assert "3.415,39 k$" in res.answer_md and "87,78 k$" in res.answer_md


@pytest.mark.data
def test_ct12_spain_vs_portugal_is_the_country_dimension_without_any_llm_call_for_the_plan(access, tmp_path):
    res, cli = ask(FIX["CT-12"]["question"], access, tmp_path)
    assert res.verified, res.meta["reasons"]
    assert cli.calls == []  # direct plan + a listing: neither the planner nor the writer is called
    assert res.meta["plan"]["group_by"] == ["Country/ Location"]
    assert "Spain 64.484,37 k$" in res.answer_md and "Portugal 4.006,95 k$" in res.answer_md
    assert "PORTUGAL" not in res.answer_md


@pytest.mark.data
def test_mm16_by_cluster_in_mid_market_is_mm_cluster(access):
    h = _hist(access, "¿Cumple el plan Mid Market en Revenue?", intent="valor",
              metrics=["Revenue", "Revenue Plan", "Revenue B/(W) Plan"], perimeter={"filters": {"Segment": "MM-PRD"}})  # fmt: skip
    plan = resolve_follow_up("¿y por cluster?", h, access, lambda *a: None)
    assert plan.group_by == ["MM-Cluster"] and plan.perimeter.filters == {"Segment": "MM-PRD"}
    assert plan.metrics == ["Revenue", "Revenue Plan", "Revenue B/(W) Plan"]


@pytest.mark.data
def test_direct_countries_plan_needs_two_countries(access):
    assert resolve_direct("Revenue de Portugal", {}, access) is None
    assert resolve_direct("Revenue de Spain frente a Portugal", {}, access).group_by == ["Country/ Location"]


# ---------------------------------------------------------------- verifier (i): the baseline answers are rejected
@pytest.mark.data
@pytest.mark.parametrize(
    ("case", "needle"),
    [
        ("AD-19", "Sub-CG = Top Client"),
        ("CL-07", "es un Cluster y la pregunta no dice Mid Market"),
        ("CT-12", "compara dos países"),
    ],
)
def test_baseline_invented_perimeters_are_rejected(access, case, needle):
    f = FIX[case]
    assert f["verified_then"] is True
    reasons = SC.check(f["question"], plan_of(case), f["answer_md"], access, None)
    assert any(needle in r for r in reasons), reasons


@pytest.mark.data
def test_mm16_baseline_cluster_inside_mid_market_is_rejected(access):
    h = _hist(access, "¿Cumple el plan Mid Market en Revenue?", intent="valor",
              metrics=["Revenue", "Revenue Plan", "Revenue B/(W) Plan"], perimeter={"filters": {"Segment": "MM-PRD"}})  # fmt: skip
    reasons = SC.check(FIX["MM-16"]["question"], plan_of("MM-16"), FIX["MM-16"]["answer_md"], access, h)
    assert any("MM-Cluster" in r and "Mid Market" in r for r in reasons)


@pytest.mark.parametrize("case", ["TC-08", "RS-18", "MM-04", "MM-10", "CT-14", "CL-19"])
def test_perimeters_that_are_explained_by_the_question_pass(case):
    plan = plan_of(case)
    assert P.unsupported_filters(plan, FIX[case]["question"], None) == []


def test_provenance_accepts_a_word_of_the_industry_and_a_client_alias():
    q = "Sales vs plan en Defense"
    assert not P.unsupported_filters(
        Plan.model_validate({"intent": "valor", "perimeter": {"filters": {"Sub-CG": "A&D"}}}), q, None
    )
    q = "¿Cuánto Revenue tiene El Corte Inglés?"
    plan = Plan.model_validate(
        {"intent": "valor", "perimeter": {"filters": {"Master Client Level 1 Name": "CORTE INGLES S.A., E"}}}
    )
    assert not P.unsupported_filters(plan, q, None)
    assert P.unsupported_filters(
        Plan.model_validate({"intent": "valor", "perimeter": {"filters": {"Portfolio": "PTF.JMP"}}}),
        "¿y por cliente?",
        None,
    )
