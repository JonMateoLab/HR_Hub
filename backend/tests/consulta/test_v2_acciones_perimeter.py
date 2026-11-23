"""ISSUE-029: a named industry or Sub-Ind (not only a Responsable block) scopes the WHOLE `acciones` package:
alerts, Missing Rev, clients and small accounts. «¿Qué hago esta semana con el bloque de Life Sciences?» used to
mix LS alerts with the whole close's Missing Rev (AIRBUS...) and clients. Expected sets come from the engine
(ConsultaTools / repository), never typed.

TRACE: REQ FR-11 (TDS §7); ADR-0025; ISSUE-029
"""

from __future__ import annotations

import pytest

from app.agents.consulta.v2.adapter import EngineDataAccess
from app.agents.consulta.v2.followup import _industry_in, resolve_direct
from app.agents.consulta.v2.planner import validate_plan
from app.analysis.requester import gather

Q = "¿Qué hago esta semana con el bloque de Life Sciences?"
CLIENT = "Master Client Level 1 Name"


def test_industry_word_in_an_action_question_is_a_sub_cg_filter():
    assert _industry_in(Q) == {"Sub-CG": "LS"}
    assert _industry_in("¿Qué hago esta semana?") == {}
    assert _industry_in("¿Qué hago esta semana con los clientes del bloque NS?") == {}


@pytest.fixture(scope="module")
def access(real_tools):
    return EngineDataAccess(real_tools)


def _actions(access, q, **raw):
    plan = validate_plan({"intent": "acciones", **raw}, q, access)
    return plan, gather(plan, access).side["actions"]


def _clients_by_gap(access, filters, metric="Revenue B/(W) Plan"):
    rows = access.tools.call(
        "top_contributors", metric=metric, by=CLIENT, filters=filters, n=500, order="asc"
    )["rows"]
    return {r["label"] for r in rows}


@pytest.mark.data
def test_direct_resolution_scopes_the_plan_to_the_named_industry(access):
    plan = resolve_direct(Q, {}, access)
    assert plan is not None and plan.intent == "acciones"
    assert plan.perimeter.block is None and plan.perimeter.filters == {"Sub-CG": "LS"}


@pytest.mark.data
def test_whole_package_is_inside_life_sciences(access):
    whole = access.actions(None, {})
    plan = resolve_direct(Q, {}, access)
    a = gather(plan, access).side["actions"]
    ls_clients = _clients_by_gap(access, {"Sub-CG": "LS"})
    # clients: only LS clients, engine order
    assert a["clients"] and {c["label"] for c in a["clients"]} <= ls_clients
    # Missing Rev: only LS contracts (none of the whole close's AIRBUS / PERFETTI ...)
    miss = _clients_by_gap(access, {"Sub-CG": "LS"}, "Missing Revenues")
    assert {t["client"] for t in a["tasks"]} <= miss
    assert not {t["client"] for t in a["tasks"]} & {t["client"] for t in whole["tasks"]} - miss
    # alerts: recomputed for the perimeter, fewer than the close's, no small-accounts alert (Sub-CG 0 is outside LS)
    rules = {x["rule"] for x in a["alerts"]}
    assert 0 < a["alerts_total"] < whole["alerts_total"]
    assert "Plan de pequeñas cuentas sin realizar" not in rules
    assert a["label"] == "Sub-CG LS" and a["component"]["title"] == "Alertas · Sub-CG LS"
    # the lenses that cannot be scoped to an industry are named, not silently mixed in
    assert a["alerts_skipped_lenses"] and "CG Lead" not in a["alerts_skipped_lenses"]


@pytest.mark.data
def test_sub_ind_perimeter_scopes_missing_rev_and_clients(access):
    plan, a = _actions(
        access, "¿Qué hago esta semana con Airbus?", perimeter={"filters": {"Sub-Ind": "Airbus"}}
    )
    assert plan.perimeter.filters == {"Sub-Ind": "Airbus"} and plan.perimeter.block is None
    miss = _clients_by_gap(access, {"Sub-Ind": "Airbus"}, "Missing Revenues")
    assert a["tasks"] and {t["client"] for t in a["tasks"]} <= miss
    assert {c["label"] for c in a["clients"]} <= _clients_by_gap(access, {"Sub-Ind": "Airbus"})
    assert a["label"] == "Sub-Ind Airbus"


@pytest.mark.data
def test_no_perimeter_is_still_the_whole_close_and_a_block_is_unchanged(access):
    _, whole = _actions(access, "¿Qué debería hacer esta semana?")
    assert whole["label"] == "el cierre" and whole["alerts_total"] >= 10
    plan, ns = _actions(access, "¿Qué debería hacer esta semana en mi cartera NS?")
    assert plan.perimeter.block == "NS" and ns["label"] == "Responsable NS"
