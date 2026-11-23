"""cset v2 baseline (2026-11-03): follow-ups that were answered «Verificada» and wrong. Each test replays a conversation on the real
close with the planner stubbed to the WRONG plan the baseline planner produced (or to nothing), so what is under test is the
engine's own resolution and the verifier, not the LLM.

Classes: list operations over the previous answer's members, roll-up, block ranking, clarifications with no referent, client
exclusions, pronoun subject, sibling swap of an entity, country pair against plan, backlog period, whole-close reset, «contra
plan», inverted exclusion, degenerate superlative, history without the turns that left no plan.

TRACE: REQ FR-11 (TDS §7); ADR-0025; cset v2 baseline 2026-11-03 (38 wrong-verified turns)
"""

from __future__ import annotations

import pytest

from app.agents.consulta.v2 import convops as CO
from app.agents.consulta.v2 import semcheck as SC
from app.agents.consulta.v2.adapter import EngineDataAccess
from app.analysis.contracts import AggregateRequest, Plan
from tests.consulta.v2_bank import ask

CLIENT = "Master Client Level 1 Name"
WRONG = {
    "intent": "valor",
    "metrics": ["Revenue"],
    "perimeter": {"filters": {}},
}  # what a lost planner answers


@pytest.fixture(scope="module")
def access(real_tools):
    return EngineDataAccess(real_tools)


def _say(access, tmp_path, hist, q, plan=None):
    res, _ = ask(q, access, tmp_path, plan or WRONG, hist)
    hist.append((q, res.answer_md, res.meta.get("plan")))
    return res


def _top6(access, tmp_path, hist):
    return _say(access, tmp_path, hist, "Los seis clientes más grandes de Top Client por revenue, con su desviación contra plan.",
                {"intent": "ranking_desviacion", "metrics": ["Revenue", "Revenue B/(W) Plan"], "n": 6, "order": "desc",
                 "group_by": [CLIENT], "perimeter": {"filters": {"Sub-CG": "Top Client"}}})  # fmt: skip


def _truth_top6(access):
    res = access.aggregate(AggregateRequest(metrics=["Revenue", "Revenue B/(W) Plan"], filters={"Sub-CG": "Top Client"},
                                            group_by=[CLIENT], order_by="Revenue", order="desc", limit=6))  # fmt: skip
    return [(r.group[CLIENT], r.values["Revenue B/(W) Plan"]) for r in res.rows]


@pytest.mark.data
def test_listop_negatives_count_and_sum_are_over_the_six_not_the_whole_perimeter(access, tmp_path):
    hist: list = []
    _top6(access, tmp_path, hist)
    truth = _truth_top6(access)
    neg = [n for n, v in truth if v < 0]
    res = _say(access, tmp_path, hist, "Quédate solo con los negativos.")
    assert res.verified, res.meta["reasons"]
    assert all(n in res.answer_md for n in neg) and not any(n in res.answer_md for n, v in truth if v >= 0)
    res = _say(access, tmp_path, hist, "¿Cuántos son?")
    assert res.verified and f"{len(neg)} de {len(neg)}" in res.answer_md
    res = _say(access, tmp_path, hist, "¿Cuánto suman de desviación?")
    total = (
        f"{sum(v for _, v in truth if v < 0):,.2f}".replace(",", "X")
        .replace(".", ",")
        .replace("X", ".")
        .replace("-", "−")
    )
    assert res.verified and total in res.answer_md


@pytest.mark.data
def test_order_them_and_which_of_those_keep_the_members_of_the_list(access, tmp_path):
    hist: list = []
    _say(access, tmp_path, hist, "Los cuatro clientes con más Sales.",
         {"intent": "ranking_desviacion", "metrics": ["Sales"], "n": 4, "order": "desc", "group_by": [CLIENT], "perimeter": {"filters": {}}})  # fmt: skip
    first = hist[0][2]
    members = CO.members(Plan.model_validate(first), access)
    assert members is not None and len(members.labels) == 4
    res = _say(access, tmp_path, hist, "Ordénalos por revenue.")
    assert res.verified and all(lab in res.answer_md for lab in members.labels)
    res = _say(access, tmp_path, hist, "¿Cuál de esos tiene mejor margen?")
    assert res.verified and all(lab in res.answer_md for lab in members.labels)


@pytest.mark.data
def test_block_ranking_then_last_count_and_sum_of_blocks(access, tmp_path):
    hist: list = []
    res = _say(
        access,
        tmp_path,
        hist,
        "Ordena los siete bloques por desviación de revenue contra plan en %, de mejor a peor.",
    )
    assert res.verified, res.meta["reasons"]
    assert res.answer_md.index("JMP") < res.answer_md.index("BP") and "17,17 %" in res.answer_md
    res = _say(access, tmp_path, hist, "El último, ¿cuánto es en k$?")
    assert res.verified and "BP" in res.answer_md and "−631,50" in res.answer_md
    res = _say(access, tmp_path, hist, "¿Cuántos están en positivo?")
    assert res.verified and "1 de 7 bloques" in res.answer_md
    res = _say(access, tmp_path, hist, "¿Y cuánto suman los negativos?")
    assert res.verified and "−3.673,05" in res.answer_md


@pytest.mark.data
def test_rollup_drops_every_filter_and_group(access, tmp_path):
    hist = [("¿Y LS por cliente?", "x", {"intent": "detalle", "metrics": ["Revenue", "Revenue Plan", "Revenue B/(W) Plan"],
                                         "group_by": [CLIENT], "perimeter": {"filters": {"Sub-CG": "LS"}}})]  # fmt: skip
    res = _say(access, tmp_path, hist, "¿Y en total, con todos los clusters?", {"intent": "detalle", "group_by": [CLIENT],
                                                                                "perimeter": {"filters": {"Sub-CG": "LS"}}})  # fmt: skip
    assert res.verified and res.meta["plan"]["perimeter"]["filters"] == {} and "−5.372,28" in res.answer_md


@pytest.mark.data
@pytest.mark.parametrize(
    "q",
    [
        "¿Y el otro grande?",
        "¿Y sin el otro?",
        "¿Y sin ellos?",
        "¿Y el segundo?",
        "¿Y el mejor?",
        "¿Y ahora el industrial?",
    ],
)
def test_a_referent_the_conversation_does_not_hold_is_asked_about(access, tmp_path, q):
    one_figure = [
        (
            "¿Cuánto revenue tiene Renfe?",
            "x",
            {"intent": "valor", "metrics": ["Revenue"], "perimeter": {"filters": {CLIENT: "RENFE"}}},
        )
    ]
    res, cli = ask(q, access, tmp_path, WRONG, one_figure)
    assert "planner" not in cli.calls and "¿" in res.answer_md and not res.meta["plan"]


@pytest.mark.data
def test_the_other_of_a_pair_is_not_asked_about(access):
    pair = Plan(
        intent="comparacion",
        metrics=["Revenue"],
        versus=[{"filters": {"Sub-CG": "LS"}}, {"filters": {"Sub-CG": "CGS"}}],
    )
    assert CO.referent_clarification("¿Y el otro?", [("q", "a", pair.model_dump())]) is None


@pytest.mark.data
def test_sibling_swap_of_an_entity_replaces_sub_ind_and_client_together(access, tmp_path):
    hist: list = []
    _say(access, tmp_path, hist, "¿Qué revenue tiene Ferrovial este mes?",
         {"intent": "valor", "metrics": ["Revenue"], "perimeter": {"filters": {"Sub-Ind": "Ferrovial", CLIENT: "GRUPO FERROVIAL, S.A"}}})  # fmt: skip
    _say(access, tmp_path, hist, "¿y Iberdrola?")
    res = _say(access, tmp_path, hist, "¿y Inditex?")
    assert res.verified, res.meta["reasons"]
    assert "594,58" in res.answer_md
    assert "IBERDROLA" not in str(res.meta["plan"]["perimeter"])


@pytest.mark.data
def test_pronoun_pins_the_leader_instead_of_reranking(access, tmp_path):
    hist: list = []
    _say(access, tmp_path, hist, "¿Cuál es el cliente más grande de mi bloque JC por revenue?",
         {"intent": "ranking_desviacion", "metrics": ["Revenue"], "n": 1, "order": "desc", "group_by": [CLIENT], "perimeter": {"block": "JC", "filters": {}}})  # fmt: skip
    res = _say(access, tmp_path, hist, "¿Y ese cliente en Sales?", {"intent": "ranking_desviacion", "metrics": ["Sales"], "n": 1,
                                                                     "group_by": [CLIENT], "perimeter": {"block": "JC", "filters": {}}})  # fmt: skip
    assert res.verified and "ACCIONA" in str(res.meta["plan"]["perimeter"]) and "94,04" in res.answer_md
    res = _say(access, tmp_path, hist, "¿Y su backlog?")
    assert res.verified and "17.531,20" in res.answer_md


@pytest.mark.data
def test_exclusion_of_clients_and_threshold_start_from_the_whole_perimeter(access, tmp_path):
    hist: list = []
    _say(access, tmp_path, hist, "CCI% del cluster Pharma.", {"intent": "valor", "metrics": ["CCI%"], "perimeter": {"filters": {"Cluster": "Pharma"}}})  # fmt: skip
    res = _say(access, tmp_path, hist, "Sin Sanofi.", None)
    assert res.verified, res.meta["reasons"]
    assert "33,76" in res.answer_md
    _say(access, tmp_path, hist, "Sin Sanofi ni Novartis.", None)
    res = _say(access, tmp_path, hist, "¿Y quitando los clientes de menos de 100 k$ de revenue?", None)
    assert res.verified, res.meta["reasons"]
    assert "34,97" in res.answer_md and "CCI%" in res.answer_md


@pytest.mark.data
def test_two_countries_against_plan_are_a_pair_not_a_share(access, tmp_path):
    hist = [
        (
            "¿Y Spain?",
            "x",
            {
                "intent": "valor",
                "metrics": ["Revenue"],
                "perimeter": {"filters": {"Country/ Location": "Spain"}},
            },
        )
    ]
    res = _say(access, tmp_path, hist, "¿Portugal va mejor o peor que Spain contra plan?",
               {"intent": "composicion", "metrics": ["Revenue"], "group_by": ["Country/ Location"], "perimeter": {"filters": {"Country/ Location": ["Portugal", "Spain"]}}})  # fmt: skip
    assert res.verified, res.meta["reasons"]
    assert "−0,63 %" in res.answer_md and "−7,66 %" in res.answer_md and "Va mejor" in res.answer_md


@pytest.mark.data
def test_backlog_period_whole_close_and_vs_plan_follow_the_last_answer(access, tmp_path):
    hist: list = []
    _say(
        access,
        tmp_path,
        hist,
        "Backlog de AM.",
        {"intent": "valor", "metrics": ["Total Backlog"], "perimeter": {"block": "AM", "filters": {}}},
    )
    res = _say(access, tmp_path, hist, "No, el del año fiscal en curso.", WRONG)
    assert (
        res.meta["plan"]["metrics"] == ["Current FY Backlog"]
        and res.meta["plan"]["perimeter"]["block"] == "AM"
    )
    res = _say(access, tmp_path, hist, "¿Y el del siguiente?", WRONG)
    assert res.meta["plan"]["metrics"] == ["Next FY Backlog"]
    ns: list = []
    _say(
        access,
        tmp_path,
        ns,
        "Revenue de NS.",
        {"intent": "valor", "metrics": ["Revenue"], "perimeter": {"block": "NS", "filters": {}}},
    )
    res = _say(access, tmp_path, ns, "Ahora el Sales total de SPP, por favor.", {"intent": "valor", "metrics": ["Sales"], "perimeter": {"block": "NS", "filters": {}}})  # fmt: skip
    assert res.verified and not res.meta["plan"]["perimeter"]["block"] and "31.116,94" in res.answer_md
    res = _say(access, tmp_path, ns, "¿Y contra plan?", {"intent": "valor", "metrics": ["Sales", "Sales Plan", "Sales B/(W) Plan"], "perimeter": {"block": "NS", "filters": {}}})  # fmt: skip
    assert res.verified and "−40.353,54" in res.answer_md


@pytest.mark.data
def test_the_follow_up_after_a_not_understood_turn_uses_the_last_answer_with_a_plan(access, tmp_path):
    bridge = {"intent": "puente_desviacion", "metrics": ["Revenue"], "perimeter": {"filters": {}}}
    hist = [("Revenue contra plan, total de SPP.", "a", {"intent": "valor", "metrics": ["Revenue", "Revenue Plan", "Revenue B/(W) Plan"], "perimeter": {"filters": {}}}),
            ("Sin las pequeñas cuentas.", "b", bridge), ("¿Y también sin Not Assigned?", "No he entendido la pregunta.", None)]  # fmt: skip
    res = _say(access, tmp_path, hist, "¿Y en Sales?", None)
    assert res.meta["plan"]["intent"] == "puente_desviacion" and res.meta["plan"]["metrics"] == ["Sales"]


@pytest.mark.data
def test_inverted_exclusion_is_repaired_and_a_degenerate_superlative_is_rejected(access, tmp_path):
    bad = {
        "intent": "ranking_desviacion",
        "metrics": ["Revenue"],
        "n": 3,
        "order": "desc",
        "group_by": ["Cluster"],
        "perimeter": {"filters": {"Sub-CG": "Top Client"}},
    }
    res, _ = ask("Los tres clusters con más revenue, sin contar Top Client.", access, tmp_path, bad)
    assert res.verified, res.meta["reasons"]
    assert (
        "International Delivery" in res.answer_md and "Top Client" not in res.answer_md.split("Perímetro")[0]
    )
    plan = Plan.model_validate(bad)
    assert SC.CO.inverted_exclusion_reasons("Los tres clusters con más revenue, sin contar Top Client.", plan)
    one = Plan(
        intent="comparacion",
        metrics=["Missing Revenues"],
        group_by=[CLIENT],
        perimeter={"filters": {CLIENT: "ANTONIO PUIG, S.A."}},
    )
    assert SC.CO.degenerate_listing_reasons("El que más tiene.", one)
    assert not SC.CO.degenerate_listing_reasons("¿Cuánto missing rev tiene Puig por cliente?", one)


@pytest.mark.data
def test_compared_with_after_a_plan_answer_ranks_by_the_plan_percentage_not_the_level(access, tmp_path):
    hist: list = []
    _say(access, tmp_path, hist, "Revenue de Mid Market contra plan, en %.",
         {"intent": "valor", "metrics": ["Revenue", "Revenue Plan", "Revenue B/(W) Plan"], "perimeter": {"filters": {"Segment": "MM-PRD"}}})  # fmt: skip
    res = _say(access, tmp_path, hist, "¿Y comparado con Top Client?", WRONG)
    assert res.verified and "−2,22 %" in res.answer_md and "−4,34 %" in res.answer_md
    assert "Va mejor: **Top Client**" in res.answer_md and "8.420,19" not in res.answer_md
    res = _say(access, tmp_path, hist, "¿Quién cumple mejor?", WRONG)
    assert res.verified and "Va mejor: **Top Client**" in res.answer_md


@pytest.mark.data
def test_sum_of_a_level_list_and_alerts_asked_as_figures(access, tmp_path):
    hist: list = []
    _say(access, tmp_path, hist, "cuantos clientes con missing rev >100",
         {"intent": "ranking_desviacion", "metrics": ["Missing Revenues"], "group_by": [CLIENT], "order": "desc", "perimeter": {"filters": {}},
          "condition": {"metric": "Missing Revenues", "op": ">", "value": 100.0, "count": True}})  # fmt: skip
    res = _say(access, tmp_path, hist, "suma?", WRONG)
    assert res.verified and "1.253,61" not in res.answer_md and "Missing Revenues" in res.answer_md
    plan = Plan(
        intent="comparacion",
        metrics=["Revenue"],
        versus=[{"filters": {"Sub-CG": "LS"}}, {"filters": {"Sub-CG": "CGS"}}],
    )
    assert CO.alerts_asked_reasons("y alertas de cada uno", plan)
    assert not CO.alerts_asked_reasons("¿cuántos clientes tiene LS?", plan)
