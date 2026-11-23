"""g16 on the REAL Sep FY27 load: LFY comparison, Responsable blocks, Missing Rev by SG, Portugal ambiguity.
Expected figures are engine-generated (ConsultaTools), never typed.

TRACE: REQ FR-09, FR-11; K-058, K-078; ADR-0025
"""

from __future__ import annotations

import pytest

from app.agents.consulta.v2 import blocks as B
from app.agents.consulta.v2.adapter import EngineDataAccess
from app.agents.consulta.v2.ambiguity import ambiguity_note
from app.agents.consulta.v2.perimeter import perimeter_text
from app.agents.consulta.v2.planner import validate_plan
from app.analysis.analyzer import analyze
from app.analysis.requester import gather

pytestmark = pytest.mark.data


@pytest.fixture(scope="module")
def access(real_tools):
    return EngineDataAccess(real_tools)


def _plan(access, q, **kw):
    base = {"intent": "valor", "metrics": ["Revenue"], "perimeter": {"filters": {}}}
    return validate_plan({**base, **kw}, q, access)


def test_lfy_question_is_a_valor_with_the_five_cci_columns(access):
    q = "¿Cómo está el margen (CCI%) frente al plan y frente al año pasado?"
    plan = _plan(access, q, metrics=["CCI%"], period="año pasado")
    assert plan.intent == "valor" and plan.metrics[-1] == "CCI% B/(W) LFY"
    g = gather(plan, access)
    analyze(g)
    shown = {f.metric: f.display for f in g.book.facts}
    k = access.tools.call("get_kpis", kpis=["CCI%", "CCI% Plan", "CCI% LFY", "CCI% B/(W) LFY"])["kpis"]
    assert shown["CCI%"] == k["CCI%"]["display"] and shown["CCI% B/(W) LFY"] == k["CCI% B/(W) LFY"]["display"]


def test_block_resolves_like_the_lens_and_overview_adds_top_clients(access):
    plan = _plan(access, "¿Cómo va el bloque NS?", perimeter={"block": "NS", "filters": {}})
    assert plan.perimeter.block == "NS" and plan.metrics == ["Revenue", "Revenue B/(W) Plan", "Sales", "CCI%"]
    assert perimeter_text(plan, "Sep FY27") == "Responsable NS (Sub-Ind: LS, Grifols) · Sep FY27 (mes)"
    g = gather(plan, access)
    f = analyze(g)
    ref = access.tools.call("get_kpis", filters={"Sub-Ind": ["LS", "Grifols"]}, kpis=["Revenue"])["kpis"]
    assert {x.display for x in g.book.facts if x.metric == "Revenue"} == {ref["Revenue"]["display"]}
    assert any(x.kind == "client_driver" for x in f)


def test_a_block_code_mistaken_for_a_sub_cg_becomes_the_block(access):
    plan = _plan(access, "¿y JMP?", perimeter={"filters": {"Sub-CG": "JMP"}})
    assert plan.perimeter.block == "JMP" and "Sub-Ind" in plan.perimeter.filters


def test_parallel_accounts_are_the_sub_inds_no_block_owns(access):
    plan = _plan(access, "¿Y las cuentas paralelas?", perimeter={"block": "Fuera de portfolio"})
    owned = B.owners.block_map()[0]
    assert plan.perimeter.block == B.OUT and not any(
        s.casefold() in owned for s in plan.perimeter.filters["Sub-Ind"]
    )
    assert perimeter_text(plan, "Sep FY27").startswith("Fuera de portfolio (Sub-Ind: ")


def test_missing_rev_by_service_group_is_a_composition(access):
    plan = _plan(access, "¿Cuánto Missing Revenue hay y en qué Service Groups?", metrics=["Missing Revenues"])
    assert plan.intent == "composicion" and plan.group_by == ["Service Group"]
    f = analyze(gather(plan, access))[0]
    assert f.data["group_count"] == 6  # the blank buckets (0, Not assigned, N/A) carry nothing


def test_portugal_ambiguity_line_is_engine_computed(access):
    q = "¿y en Portugal?"
    plan = _plan(access, q, metrics=["Revenue B/(W) Plan"], perimeter={"filters": {"Sub-CG": "PORTUGAL"}})
    ctry = access.tools.call(
        "get_kpis", filters={"Country/ Location": "Portugal"}, kpis=["Revenue B/(W) Plan"]
    )
    note = ambiguity_note(plan, q, access)
    assert ctry["kpis"]["Revenue B/(W) Plan"]["display"] in note and "Sub-CG" in note
    assert ambiguity_note(plan, "¿y en el país Portugal?", access) == ""
