"""Hold-out stream 2 (PLANFAIL, QV-05): a mention the plan legitimately covers counts as consumed; a really ignored
one is still rejected. Synthetic questions and plans only, several phrasings per cause."""

from __future__ import annotations

import pytest

from tests.consulta.v4.e2e_support import VS, q1, s
from tests.consulta.v4.ho2_support import qv_codes

SUBCG = {"kind": "dim", "name": "Sub-CG"}


def rank_by_subcg(key="Revenue", **kw):
    return q1(s("ranking", measures=[{"key": key}], group_by=[SUBCG], **kw))


# ---- A. «compara…» / «vs» is not a second slot --------------------------------------------------------------------
@pytest.mark.parametrize("q", ["Compara Revenue por Sub-CG", "Compárame el Revenue por Sub-CG", "Revenue por Sub-CG: compáralos"])
def test_compare_by_group_is_a_grouped_ranking(tools, q):
    assert qv_codes(tools, q, rank_by_subcg()) == []


@pytest.mark.parametrize("q", ["Sales vs el año pasado", "Dame Sales vs año pasado", "¿Cómo va Sales vs el año pasado?"])
def test_vs_word_before_a_base_is_part_of_the_base(tools, q):
    plan = q1(s(measures=[{"key": "Sales"}, {"key": "Sales", "vs": VS("lfy", "abs")}, {"key": "Sales", "vs": VS("lfy", "pct")}]))
    assert qv_codes(tools, q, plan) == []


def test_vs_word_in_a_ranking_over_clients(tools):
    plan = q1(s("ranking", measures=[{"key": "Sales", "vs": VS("lfy", "abs")}], group_by=[SUBCG], limit=3))
    assert qv_codes(tools, "Los 3 Sub-CG que más caen en Sales vs año pasado", plan) == []


def test_compare_with_nothing_compared_is_still_rejected(tools):
    assert qv_codes(tools, "Compara Revenue", q1(s(measures=[{"key": "Revenue"}]))) == [("QV-05", "m1")]


# ---- B. «cuántos meses de …» asks an amount, not a count ------------------------------------------------------------
@pytest.mark.parametrize("q", ["¿Cuántos meses de backlog hay?", "cuantos meses de cobertura de backlog tenemos", "¿Y cuántos meses de backlog son?"])
def test_how_many_months_of_is_an_amount(tools, q):
    plan = q1(s(measures=[{"key": "Backlog Months"}, {"key": "Total Backlog"}]))  # the months AND the backlog they cover
    assert qv_codes(tools, q, plan) == []


def test_how_many_clients_is_still_a_count(tools):
    assert qv_codes(tools, "¿Cuántos clientes hay?", q1(s(measures=[{"key": "Revenue"}]))) != []


# ---- C. «los cuatro KPIs»: the number counts what the plan lists ---------------------------------------------------
@pytest.mark.parametrize("q", ["Los cuatro KPIs: Sales, Revenue, CCI% y Missing Rev", "dame las 4 medidas Sales, Revenue, CCI% y Missing Rev"])
def test_a_count_of_the_listed_measures_is_consumed(tools, q):
    plan = q1(s(measures=[{"key": k} for k in ("Sales", "Revenue", "CCI%", "Missing Revenues")]))
    assert qv_codes(tools, q, plan) == []


def test_a_count_matching_nothing_is_still_rejected(tools):
    plan = q1(s(measures=[{"key": "Sales"}, {"key": "Revenue"}]))
    assert qv_codes(tools, "Los cuatro KPIs: Sales y Revenue", plan) != []


# ---- D. a definition covers the words it is about ------------------------------------------------------------------
@pytest.mark.parametrize(
    "q", ["¿Por qué Sales no vale como Revenue?", "Qué significa Sales frente a Revenue", "¿En qué se diferencia Revenue de Sales?"]
)
def test_a_definition_consumes_its_metrics_and_why(tools, q):
    for term in ("m1", "m2", "m3"):
        # whichever term the translator picked, the other definable words / the «por qué» do not need a slot
        codes = qv_codes(tools, q, q1(s("definicion", definition={"term": term})))
        assert not [c for c in codes if c[0] == "QV-05"] or [c for c in codes if c[0] == "QV-04"], (q, term, codes)


def test_a_definition_does_not_swallow_a_perimeter(tools):
    codes = qv_codes(tools, "Qué es Revenue en Life Sciences", q1(s("definicion", definition={"term": "m2"})))
    assert any(c[0] == "QV-05" for c in codes)
