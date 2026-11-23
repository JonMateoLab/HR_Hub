"""g16 (battery 2026-10-27): deterministic planner guards, follow-ups, spp_data stripping, count display.

TRACE: REQ FR-11 (TDS §7); ADR-0025
"""

from __future__ import annotations

import pytest

from app.agents.consulta import catalog as C
from app.agents.consulta import verify as V
from app.agents.consulta.v2 import blocks as B
from app.agents.consulta.v2 import guards as G
from app.agents.consulta.v2.followup import _CLIENTS, _SWAP, _perimeter_of
from app.agents.consulta.v2.pipeline import SPP_DATA_TAG
from app.agents.consulta.v2.planner import PlanError, validate_plan

Q7 = "¿Cómo está el margen (CCI%) frente al plan y frente al año pasado?"


@pytest.mark.parametrize(
    "q,expected",
    [
        (Q7, True),
        ("¿Cómo va LS vs LFY?", True),
        ("Revenue frente al año anterior", True),
        ("¿Cuánto fue el año pasado?", False),  # no comparison word: another period
        ("¿Cómo fue octubre?", False),
    ],
)
def test_lfy_comparison_detection(q, expected):
    assert G.is_lfy_comparison(q) is expected


def test_cci_vs_plan_and_lfy_expands_to_the_five_columns():
    assert G.expand_metrics(["CCI%"], Q7) == [
        "CCI%", "CCI% Plan", "CCI% B/(W) Plan", "CCI% LFY", "CCI% B/(W) LFY",
    ]  # fmt: skip


def test_a_deviation_comes_with_real_and_plan():
    assert G.expand_metrics(["Revenue B/(W) Plan"], "x") == ["Revenue", "Revenue Plan", "Revenue B/(W) Plan"]
    assert G.expand_metrics(["Revenue"], "Revenue vs año pasado") == ["Revenue", "Rev GILC%"]


def test_group_by_inferred_from_en_que_service_group():
    q = "¿Cuánto Missing Revenue hay y en qué Service Groups?"
    assert G.infer_group_by(q) == "Service Group"
    assert G.infer_group_by("¿Cuánto Revenue hay en LS?") is None
    assert G.group_intent(["Missing Revenues"]) == "composicion" and G.group_intent(["CCI%"]) == "comparacion"


def test_overview_and_vague():
    assert G.is_overview("¿Cómo va el bloque NS?") and not G.is_overview("¿Cómo va el Revenue de NS?")
    assert G.is_vague_request("Dame los datos") and not G.is_vague_request("Dame los datos de Revenue de LS")
    assert G.CLARIFY.count("\n- ") == 3


def test_block_detection_in_filters_and_words():
    assert B.split_block({"Sub-CG": "JMP"}, "¿y JMP?")[0] == "JMP"  # a code mistaken for a Sub-CG
    assert B.split_block({"Responsable": "ns"}, "x") == ("NS", {})
    assert B.split_block({}, "¿Cómo va el bloque NS?")[0] == "NS"
    assert B.split_block({}, "¿Y las cuentas paralelas?")[0] == B.OUT
    assert B.split_block({"Sub-CG": "LS"}, "¿Cómo va LS?") == (None, {"Sub-CG": "LS"})


def test_block_sub_inds_come_from_the_lens_config():
    assert B.sub_inds_of("NS", None) == ["ls", "grifols"]
    with pytest.raises(C.ToolError):
        B.sub_inds_of("XX", None)


def test_followup_patterns():
    assert _SWAP.match("¿y JMP?") and _perimeter_of("JMP") == {"block": "JMP"}
    assert _perimeter_of("Portugal") == {"filters": {"Sub-CG": "PORTUGAL"}}
    assert _perimeter_of("el Revenue") is None
    assert _CLIENTS.match("¿qué clientes lo explican?") and _CLIENTS.match("¿y por cliente?")
    assert not _CLIENTS.match("¿Qué clientes explican la caída de Sales vs plan en Life Sciences?")


def test_count_is_a_plain_integer():
    assert C.value_obj(9, "count")["display"] == "9"


def test_spp_data_fence_is_stripped_and_flagged():
    md = "- **<spp_data>SANOFI</spp_data>**: −1,00 k$"
    assert SPP_DATA_TAG.sub("", md) == "- **SANOFI**: −1,00 k$"
    ok = V.verify("Hola", [], {}, "")
    bad = V.verify("Hola <spp_data>X</spp_data>", [], {}, "")
    assert ok.ok and not bad.ok and any("spp_data" in r for r in bad.reasons)


class _NoData:  # a LFY question must not need data to be rejected as «otro periodo»
    load_id = "x"
    period_label = "Sep FY27"

    def period_tokens(self):
        return {"sep", "fy27", "q1"}


def test_sin_fuente_for_lfy_comparison_is_sent_back_to_the_planner():
    raw = {"intent": "sin_fuente", "topic": "otros periodos", "period": "año pasado"}
    with pytest.raises(PlanError, match="LFY"):
        validate_plan(raw, Q7, _NoData())
    out = validate_plan(raw, "¿Cómo fue el año pasado?", _NoData())
    assert out.intent == "sin_fuente"  # without a comparison word it is still another period


def test_deviation_ranking_is_worst_first_unless_the_question_says_positive():
    m = ["Revenue B/(W) Plan"]
    assert G.wants_worst_first("¿Cuáles son los 3 clientes con más desviación vs plan?", m)
    assert not G.wants_worst_first("¿Qué clientes están mejor que el plan?", m)
    assert not G.wants_worst_first("¿Top 3 por CCI%?", ["CCI%"])


def test_table_question_names_every_metric():
    q = "Dame una tabla de Revenue y CCI% por Sub-CG"
    assert G.asks_for_table(q) and G.metrics_in_question(q) == ["Revenue", "CCI%"]
    assert G.infer_group_by(q) == "Sub-CG"
