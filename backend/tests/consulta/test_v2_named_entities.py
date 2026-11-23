"""What the question names must reach the plan (ISSUE-035): the verifier's reverse provenance check.

Two answers were «Verificada» and wrong on 2026-11-03: «SPP sin Portugal (país): Revenue y Sales» planned with no
exclusion (the answer listed and totalled Portugal) and «revenue de Sanofy y de Novatis» planned with no client (the
answer was the top 20). The numeric verifier cannot see either: every figure existed. The unit tests use invented
clients; the `data` tests replay the two real plans with `FakeCli` (no LLM).

TRACE: REQ FR-11, FR-13 (TDS §7); ADR-0025; ISSUE-035
"""

from __future__ import annotations

from typing import Any

import pytest

from app.agents.consulta import catalog as C
from app.agents.consulta.semantic import fold
from app.agents.consulta.v2 import entities as E
from app.agents.consulta.v2 import semcheck as SC
from app.agents.consulta.v2.adapter import EngineDataAccess
from app.analysis.contracts import Perimeter, Plan
from tests.consulta.v2_bank import ask

CLIENT = "Master Client Level 1 Name"
COUNTRY = "Country/ Location"
ZORBLAX, QUINTEL = "ZORBLAX CORP", "QUINTELLIA SA"
CLIENTS = {"zorblax": ZORBLAX, "zorblacs": ZORBLAX, "quintellia": QUINTEL, "quintelia": QUINTEL}


class FakeData:
    """Resolves clients like the engine (alias / near match) and lists three countries."""

    def canonical_filters(self, filters: dict[str, Any]) -> dict[str, Any]:
        out = {}
        for dim, val in filters.items():
            if dim != CLIENT:
                out[dim] = val
                continue
            hit = CLIENTS.get(fold(str(val)))
            if hit is None:
                raise C.ToolError(f"Cliente no encontrado: '{val}'")
            out[dim] = hit
        return out

    def dimension_values(self, dim: str, limit: int = 40) -> list[str]:
        return ["N/A", "Portugal", "Spain"] if dim == COUNTRY else []


def plan(filters: dict[str, Any] | None = None, group_by: list[str] | None = None, **kw: Any) -> Plan:
    return Plan(
        intent=kw.pop("intent", "detalle"), metrics=["Revenue"], group_by=group_by,
        perimeter=Perimeter(filters=filters or {}), **kw,
    )  # fmt: skip


D = FakeData()


# ---------------------------------------------------------------- recognisers
def test_a_typo_of_two_clients_names_both():
    assert E.named_clients("revenue de Zorblacs y de Quintelia", D) == [ZORBLAX, QUINTEL]


def test_a_cue_is_an_exclusion_only_before_an_entity():
    assert E.excluded("SPP sin Portugal (país): Revenue", D) == (["Portugal"], [])
    assert E.excluded("Revenue excepto Zorblax", D) == ([], [ZORBLAX])
    for q in (
        "Revenue sin contar pequeñas cuentas",  # the small-accounts rule
        "Revenue sin Missing Rev",  # a metric
        "clientes con B2B menos de 0,5",  # a threshold
        "Revenue sin Sonae Portugal",  # «Portugal» belongs to a client: not the country
    ):
        assert E.excluded(q, D) == ([], []), q


def test_an_excluded_entity_is_not_asked_for():
    assert E.named_positive("Revenue de Zorblax sin Portugal", D) == ([], [ZORBLAX])
    assert E.named_positive("Revenue de Spain sin Portugal", D) == (["Spain"], [])


# ---------------------------------------------------------------- the verifier (a): named, absent from the plan
def test_a_named_client_missing_from_the_plan_is_rejected():
    why = SC.entity_reasons("revenue de Zorblacs y de Quintelia", plan(group_by=[CLIENT]), None, D)
    assert len(why) == 2 and ZORBLAX in why[0] and QUINTEL in why[1]


def test_the_named_clients_in_the_filter_pass_even_misspelt():
    p = plan({CLIENT: [ZORBLAX, QUINTEL]}, group_by=[CLIENT])
    assert SC.entity_reasons("revenue de Zorblacs y de Quintelia", p, None, D) == []


def test_a_follow_up_carries_the_client_of_the_conversation():
    carried = {CLIENT: ZORBLAX}
    assert SC.entity_reasons("¿y el CCI% de Zorblax?", plan(), carried, D) == []


def test_a_ranking_may_list_the_named_client_as_a_row():
    q, p = "¿en qué posición está Zorblax en el ranking de revenue?", plan(group_by=[CLIENT])
    assert SC.entity_reasons(q, p, None, D, f"1. {ZORBLAX} 10 k$") == []
    assert SC.entity_reasons(q, p, None, D, "1. OTRO 10 k$")  # not among the rows shown: rejected


def test_a_named_country_needs_a_filter_or_a_country_breakdown():
    q = "Revenue de Spain frente a Portugal"
    assert SC.entity_reasons(q, plan(), None, D)
    assert SC.entity_reasons(q, plan(group_by=[COUNTRY]), None, D) == []
    assert (
        SC.entity_reasons("Revenue en Portugal", plan({"Sub-CG": "PORTUGAL"}), None, D) == []
    )  # the Sub-CG is Portugal
    assert SC.entity_reasons(q, plan({"Sub-CG": "PORTUGAL"}), None, D)  # but Spain is still missing


# ---------------------------------------------------------------- the verifier (b): excluded, still in the plan
def test_an_exclusion_the_plan_lost_is_rejected():
    q = "SPP sin Portugal (país): Revenue y Sales"
    lost = SC.entity_reasons(q, plan(group_by=[COUNTRY]), None, D)
    assert lost and "excluye Portugal" in lost[0]
    assert SC.entity_reasons(q, plan({COUNTRY: ["Portugal", "Spain"]}), None, D)  # still holds it


def test_a_filter_with_every_other_country_is_the_exclusion():
    q = "SPP sin Portugal (país): Revenue y Sales"
    assert SC.entity_reasons(q, plan({COUNTRY: ["N/A", "Spain"]}, group_by=[COUNTRY]), None, D) == []


def test_an_excluded_client_needs_a_client_filter_without_it():
    q = "Revenue por cliente excepto Zorblax"
    assert SC.entity_reasons(q, plan(group_by=[CLIENT]), None, D)
    assert SC.entity_reasons(q, plan({CLIENT: [QUINTEL]}, group_by=[CLIENT]), None, D) == []


@pytest.mark.parametrize(
    "q",
    ["Revenue sin contar pequeñas cuentas", "Revenue sin Missing Rev", "clientes con B2B menos de 0,5"],
)
def test_the_other_senses_of_sin_and_menos_raise_nothing(q):
    assert SC.entity_reasons(q, plan(group_by=[CLIENT]), None, D) == []


# ---------------------------------------------------------------- the planner repairs what it can
def test_the_exclusion_becomes_every_other_country():
    out = E.repair_filters({}, "SPP sin Portugal (país): Revenue y Sales", None, D)
    assert out == {COUNTRY: ["N/A", "Spain"]}


def test_a_country_filter_that_holds_the_excluded_one_loses_it():
    out = E.repair_filters({COUNTRY: ["Portugal", "Spain"]}, "Revenue sin Portugal", None, D)
    assert out == {COUNTRY: ["Spain"]}


def test_the_named_clients_become_the_filter_of_a_plan_without_clients():
    out = E.repair_filters({}, "revenue de Zorblacs y de Quintelia", None, D)
    assert out == {CLIENT: [ZORBLAX, QUINTEL]}
    ranking = "top 3 clientes: Zorblax primero"
    assert E.repair_filters({}, ranking, None, D) == {}  # a ranking: the named client may be a row


# ---------------------------------------------------------------- the two real answers (data lane)
LOST_EXCLUSION = {
    "intent": "detalle", "metrics": ["Revenue", "Sales"], "perimeter": {"filters": {}},
    "group_by": [COUNTRY],
}  # fmt: skip
LOST_CLIENTS = {
    "intent": "comparacion", "metrics": ["Revenue"], "perimeter": {"filters": {}}, "group_by": [CLIENT],
}  # fmt: skip


@pytest.fixture()
def real_data(real_tools):
    return EngineDataAccess(real_tools)


@pytest.mark.data
def test_sin_portugal_leaves_portugal_out_of_the_answer(real_data, tmp_path):
    res, _ = ask("SPP sin Portugal (país): Revenue y Sales", real_data, tmp_path, LOST_EXCLUSION)
    assert res.error is None and res.verified, res.meta.get("unverified_reasons")
    assert "Portugal" not in res.answer_md and "Spain" in res.answer_md


@pytest.mark.data
def test_two_misspelt_clients_are_the_two_rows(real_data, tmp_path):
    res, _ = ask("revenue de Sanofy y de Novatis", real_data, tmp_path, LOST_CLIENTS)
    assert res.error is None and res.verified, res.meta.get("unverified_reasons")
    assert "SANOFI" in res.answer_md and "NOVARTIS" in res.answer_md
    assert "AIRBUS" not in res.answer_md  # the top 20 was the wrong answer


@pytest.mark.data
@pytest.mark.parametrize(
    ("q", "p"),
    [
        ("SPP sin Portugal (país): Revenue y Sales", LOST_EXCLUSION),
        ("revenue de Sanofy y de Novatis", LOST_CLIENTS),
    ],
)
def test_the_verifier_rejects_the_lost_entities_by_itself(real_data, q, p):
    """Even if the planner repair were bypassed, the plan as the LLM drew it is never «verified»."""
    why = SC.entity_reasons(q, Plan.model_validate(p), None, real_data)
    assert why, "the plan lost what the question named and the verifier let it through"
