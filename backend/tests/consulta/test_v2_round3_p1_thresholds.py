"""Round 3, P1 remainder (qset 2026-10-28): ratio thresholds («CCI% inferior al 20 %»), sign («margen negativo»), zero
(«a cero de Revenue»), vs-LFY («bajan vs año pasado») and «que tengan algo» predicates are conditions the ENGINE counts
and lists (no writer, no «el paquete no trae el recuento»). Expected counts: the engine's (qset truth pool).

TRACE: REQ FR-11 (TDS §7); ADR-0025, ADR-0038; qset TRIAGE P1 (S075 S080 S083 S085 S086 S071 S082)
"""

from __future__ import annotations

import pytest

from app.agents.consulta.v2 import rules as R
from app.agents.consulta.v2.adapter import EngineDataAccess
from tests.consulta.v2_bank import ask

ANY_PLAN = {"intent": "valor", "metrics": ["Revenue"], "perimeter": {"filters": {}}}


@pytest.mark.parametrize(
    "q,metric,op,value",
    [
        ("¿Cuántos clientes tienen un CCI% inferior al 20 %?", "CCI%", "<", 0.2),
        ("clientes con margen negativo, cuántos y cuáles", "CCI%", "<", 0.0),
        ("¿Qué clientes pasan del 50 % de margen y cuántos son? (solo con Revenue relevante)", "CCI%", ">", 0.5),
        ("¿Cuántos clientes están a cero de Revenue?", "Revenue", "==", 0.0),
        ("¿Cuántos clientes no tienen Revenue?", "Revenue", "==", 0.0),
        ("Cuántos clientes bajan vs año pasado", "Revenue B/(W) LFY", "<", 0.0),
        ("¿Cuántos clientes crecen frente al año pasado?", "Revenue B/(W) LFY", ">", 0.0),
        ("¿Cuántos clientes caen más de 10 % vs año pasado?", "Rev GILC%", "<", -0.1),
        ("¿Cuántos clientes tienen GILC negativo?", "Rev GILC%", "<", 0.0),
        ("Los 5 clientes con menos Revenue (que tengan algo)", "Revenue", ">=", 1.0),
        ("¿Cuántos clientes tienen más de 10.000 k$ de backlog?", "Total Backlog", ">", 10000.0),
        ("clientes con CCI% menor de 10 pp", "CCI%", "<", 0.1),
        ("¿Cuántos clientes tienen CCI% B/(W) Plan inferior a -2 pp frente al plan?", "CCI% B/(W) Plan", "<", -0.02),
    ],
)
def test_the_predicate_is_a_condition(q, metric, op, value):
    (c,) = R.conditions(q)
    assert (c.metric, c.op, round(c.value, 6)) == (metric, op, value)


def test_a_question_without_a_predicate_is_not_a_condition():
    assert R.conditions("¿Cómo va Revenue frente al año pasado?") == []
    assert R.conditions("¿Cuántos clientes tienen Missing Rev?") != []  # unchanged: «tienen X» = X > 0
    assert R.conditions("¿Cuánto Revenue tienen los clientes que crecen?") == []


@pytest.fixture(scope="module")
def access(real_tools):
    return EngineDataAccess(real_tools)


@pytest.mark.data
@pytest.mark.parametrize(
    "q,counts",
    [
        ("¿Cuántos clientes tienen un CCI% inferior al 20 %?", ("20", "52")),  # S075
        ("clientes con margen negativo, cuántos y cuáles", ("6", "23")),  # S080: 23 over every Revenue>0, 6 over the material base
        ("Cuántos clientes bajan vs año pasado", ("74", "137", "128")),  # S083
        ("¿Qué clientes pasan del 50 % de margen y cuántos son? (solo con Revenue relevante)", ("9",)),  # S085
        ("¿Cuántos clientes tienen más de 10.000 k$ de backlog?", ("24",)),  # S082
    ],
)
def test_counts_come_from_the_engine_without_the_writer(access, tmp_path, q, counts):
    res, cli = ask(q, access, tmp_path, ANY_PLAN)
    assert res.verified, res.meta["reasons"]
    assert cli.calls == ["planner"]  # the engine's sentence: no writer
    assert any(f"{c} de " in res.answer_md for c in counts), res.answer_md[:300]
    assert "no trae" not in res.answer_md and "no puedo dar" not in res.answer_md.lower()


@pytest.mark.data
def test_s086_clients_at_zero_revenue_are_counted(access, tmp_path):
    res, cli = ask("¿Cuántos clientes están a cero de Revenue?", access, tmp_path, ANY_PLAN)
    assert res.verified, res.meta["reasons"]
    from app.agents.consulta.v2.rules import CLIENT_DIM
    from app.analysis.analyzer import is_small_accounts
    from app.analysis.contracts import AggregateRequest

    rows = access.aggregate(AggregateRequest(metrics=["Revenue"], group_by=[CLIENT_DIM])).rows
    truth = sum(1 for r in rows if not is_small_accounts(r.group[CLIENT_DIM]) and abs(r.values["Revenue"] or 0) < 0.005)
    n = int(res.answer_md.split(" de ")[0].replace(".", ""))
    assert n == truth and n > 100, res.answer_md[:200]  # the qset's 172 is a narrower universe (clients with MMB rows)
    assert "a cero en Revenue" in res.answer_md


@pytest.mark.data
def test_s071_the_five_smallest_positive_revenues(access, tmp_path):
    res, _ = ask("Los 5 clientes con menos Revenue (que tengan algo)", access, tmp_path, ANY_PLAN)
    assert res.verified, res.meta["reasons"]
    for must in ("ROLABO OUTSOURCING", "1,39 k$", "EL POZO", "1,42 k$", "GP PHARM", "1,71 k$"):
        assert must in res.answer_md, must
    assert "GE VERNOVA" not in res.answer_md and "ZABALA" not in res.answer_md
