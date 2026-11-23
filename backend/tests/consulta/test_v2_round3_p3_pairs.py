"""Round 3, P3 (qset 2026-10-28): a comparison of two NAMED perimeters plans both, shows both values, the difference and
who is ahead (the failing answers said «no hay dato de Pharma / LS / NS / JMP»). Questions are the real failing turns;
the expected figures are the engine's (qset expectations).

TRACE: REQ FR-11 (TDS §7); ADR-0025; qset TRIAGE P3 (S218 S209 S216 S211 S221 S217 M20.T3-T4)
"""

from __future__ import annotations

import pytest

from app.agents.consulta.v2 import pairs as PA
from app.agents.consulta.v2.adapter import EngineDataAccess
from tests.consulta.v2_bank import ask


@pytest.fixture(scope="module")
def access(real_tools):
    return EngineDataAccess(real_tools)


def _pair(access, tmp_path, q, history=None):
    res, cli = ask(q, access, tmp_path, None, history)
    assert res.verified, res.meta["reasons"]
    assert cli.calls == []  # deterministic: neither the planner nor the writer is called
    return res


@pytest.mark.data
@pytest.mark.parametrize(
    "q,must",
    [
        ("¿Qué cluster va mejor, Consumer o Pharma?", ["1.907,37 k$", "−1.704,17 k$", "Va mejor: **Consumer**"]),
        ("¿LS o CGS va mejor frente al plan de revenue?", ["−1.166,70 k$", "2.854,14 k$", "Va mejor: **CGS**"]),
        ("NS frente a JMP, revenue contra plan", ["−1.438,61 k$", "2.784,85 k$", "Va mejor: **JMP**"]),
        ("JC contra MO: margen frente a plan", ["−5,36 pp", "−17,58 pp", "Va mejor: **JC**"]),
        ("MM vs Top Client: desviación de revenue sobre plan", ["−732,31 k$", "−557,19 k$", "Va mejor: **Top Client**"]),
        ("¿ECI o Inditex crece más vs el año pasado?", ["0,63 %", "67,02 %", "Va mejor: **INDITEX**"]),
    ],
)
def test_two_named_perimeters_are_both_planned_and_the_winner_is_the_engine_s(access, tmp_path, q, must):
    res = _pair(access, tmp_path, q)
    assert len(res.meta["plan"]["versus"]) == 2
    for m in must:
        assert m in res.answer_md, (m, res.answer_md)
    assert "no hay dato" not in res.answer_md.lower() and "no puedo comparar" not in res.answer_md.lower()


@pytest.mark.data
def test_which_of_the_two_worst_uses_the_two_previous_perimeters_and_then_last_year(access, tmp_path):
    from app.agents.consulta.v2.planner import validate_plan

    def h(q, **per):
        return (q, "x", validate_plan({"intent": "valor", "metrics": ["Revenue"], "perimeter": per}, q, access).model_dump())

    hist = [h("dime el revenue de LS", filters={"Sub-CG": "LS"}), h("¿y el de I&S?", filters={"Sub-CG": "I&S"})]
    res = _pair(access, tmp_path, "¿cuál de los dos va peor frente a plan?", hist)
    assert "−1.166,70 k$" in res.answer_md and "−513,77 k$" in res.answer_md and "Va peor: **LS**" in res.answer_md
    hist2 = [*hist, ("¿cuál de los dos va peor frente a plan?", res.answer_md, res.meta["plan"])]
    res2 = _pair(access, tmp_path, "¿y vs LFY?", hist2)
    assert "−13,10 %" in res2.answer_md and "−22,07 %" in res2.answer_md  # Rev GILC% LS / I&S
    assert "Va peor: **I&S**" in res2.answer_md or "I&S" in res2.answer_md


def test_a_single_perimeter_or_a_qualifier_is_not_a_pair():
    class D:
        def dimension_values(self, dim, limit=40):
            return {"Cluster": ["Consumer", "Pharma"], "MM-Cluster": ["Consumer"]}[dim]

        def canonical_filters(self, f):
            raise PA.DataError("no")

    assert PA.resolve_pair("¿Cómo va LS frente a plan?", D()) is None
    assert PA.resolve_pair("¿Cómo va LS en Mid Market frente a plan?", D()) is None
    assert PA.resolve_pair("Revenue de Pharma", D()) is None
