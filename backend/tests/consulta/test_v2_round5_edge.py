"""Round 5, bank MM-17 (WRONG-VERIFIED) «¿y solo Accenture Edge?» after the Mid Market plan question: the plan filtered the Client Designation H1 column
(Revenue 8.881,17 k$) instead of Segment Classification-NEW (10.228,60 k$): same value in three columns, a silent wrong figure.

TRACE: REQ FR-11; ADR-0025; bank MM-17
"""

from __future__ import annotations

import pytest

from app.agents.consulta.v2 import perimeter as P
from app.agents.consulta.v2.adapter import EngineDataAccess
from app.analysis.contracts import Plan
from tests.consulta.v2_bank import ask

H1 = "Client Designation H1 Official (Acc Edge/Edge Gov)"


@pytest.fixture(scope="module")
def access(real_tools):
    return EngineDataAccess(real_tools)


def test_edge_without_a_designation_word_is_the_segment_classification():
    assert P.repoint_edge_columns({"Segment": "MM-PRD", H1: "Accenture Edge"}, "¿y solo Accenture Edge?", None) == {
        "Segment": "MM-PRD", "Segment Classification-NEW": "Accenture Edge"}  # fmt: skip
    assert P.repoint_edge_columns({H1: "Edge Governed"}, "¿y los Edge Governed?", None) == {H1: "Edge Governed"}
    assert P.repoint_edge_columns({H1: "Accenture Edge"}, "designación H1 Accenture Edge", None) == {H1: "Accenture Edge"}


def test_filter_supported_rejects_the_designation_column_without_its_word():
    assert not P.filter_supported(P._dim_of(H1), "Accenture Edge", "¿y solo Accenture Edge?", {}, None, None)


@pytest.mark.data
def test_mm17_only_accenture_edge(access, tmp_path):
    prev = Plan.model_validate({"intent": "valor", "metrics": ["Revenue", "Revenue Plan", "Revenue B/(W) Plan"], "perimeter": {"filters": {"Segment": "MM-PRD"}}}).model_dump()
    bad = {"intent": "valor", "metrics": ["Revenue", "Revenue Plan", "Revenue B/(W) Plan"],
           "perimeter": {"filters": {"Segment": "MM-PRD", H1: "Accenture Edge"}}, "follow_up_of": "¿Cumple el plan Mid Market en Revenue?"}  # fmt: skip
    res, _ = ask("¿y solo Accenture Edge?", access, tmp_path, bad, [("¿Cumple el plan Mid Market en Revenue?", "x", prev)])
    assert res.verified, res.meta["reasons"]
    assert "10.228,60" in res.answer_md and "8.881" not in res.answer_md
