"""Round 3, P2 remainder (qset 2026-10-28): a follow-up carries the LIST it refers to: «¿cuáles son los 3 mayores de esos?»
(the set of the previous threshold answer), «ordénalos de peor a mejor» (the clients of the last three turns), «¿y qué hago
con él?» (the client of the previous answer). The histories are the failing conversations (M13, M33, M39).

TRACE: REQ FR-11 (TDS §7); ADR-0025, ADR-0038 §3; qset TRIAGE P2 (M13.T2 M33.T4 M39.T4)
"""

from __future__ import annotations

import pytest

from app.agents.consulta.v2 import followup as FU
from app.agents.consulta.v2.adapter import EngineDataAccess
from app.agents.consulta.v2.planner import validate_plan
from tests.consulta.v2_bank import ask


@pytest.fixture(scope="module")
def access(real_tools):
    return EngineDataAccess(real_tools)


def _turn(access, q, **raw):
    filters = (raw.get("perimeter") or {}).get("filters") or {}
    plan = validate_plan({"perimeter": {"filters": {}}, **raw}, q, access, carried=filters)  # the perimeter the turn really had
    return (q, "x", plan.model_dump())


@pytest.mark.parametrize(
    "q,order",
    [("de peor a mejor", "asc"), ("de mejor a peor", "desc"), ("de menor a mayor", "asc"), ("los 3 mayores", "desc"), ("los menores", "asc"), ("sin más", None)],
)
def test_order_words(q, order):
    assert FU._words_order(q, None) == order


@pytest.mark.data
def test_m13_t2_the_three_largest_of_the_long_tail_are_ranked_inside_the_set(access, tmp_path):
    t1 = _turn(access, "¿Cuántos clientes de MM tienen menos de 100 k$ de Revenue?", intent="ranking_desviacion",
               metrics=["Revenue"], group_by=["Master Client Level 1 Name"], perimeter={"filters": {"Segment": "MM-PRD"}})  # fmt: skip
    res, cli = ask("¿cuáles son los 3 mayores de esos?", access, tmp_path, None, [t1])
    assert res.verified, res.meta["reasons"]
    assert res.meta["plan"]["condition"]["op"] == "<" and res.meta["plan"]["n"] == 3 and res.meta["plan"]["order"] == "desc"
    for must in ("MELIÁ HOTELS INTERNATIONAL 72,85 k$", "PARFOIS-BARATA & RAMILO S.A 66,92 k$", "GRUPO AZEVEDOS 61,40 k$"):
        assert must in res.answer_md, must
    assert "RENFE" not in res.answer_md and cli.calls == []


@pytest.mark.data
def test_m33_t4_order_them_ranks_puig_acciona_and_sonae(access, tmp_path):
    hist = [
        _turn(access, "Puig vs plan", intent="valor", metrics=["Revenue", "Revenue Plan", "Revenue B/(W) Plan"],
              perimeter={"filters": {"Master Client Level 1 Name": "Puig"}}),
        _turn(access, "¿y Acciona?", intent="valor", metrics=["Revenue", "Revenue Plan", "Revenue B/(W) Plan"],
              perimeter={"filters": {"Master Client Level 1 Name": "Acciona"}}),
        _turn(access, "¿y Sonae?", intent="valor", metrics=["Revenue", "Revenue Plan", "Revenue B/(W) Plan"],
              perimeter={"filters": {"Master Client Level 1 Name": "Sonae"}}),
    ]  # fmt: skip
    res, cli = ask("ordénalos de peor a mejor", access, tmp_path, None, hist)
    assert res.verified, res.meta["reasons"]
    a = res.answer_md
    assert a.index("SONAE") < a.index("ACCIONA") < a.index("PUIG")
    for must in ("−706,60 k$", "−450,10 k$", "−176,91 k$"):
        assert must in a, must
    assert cli.calls == []


@pytest.mark.data
def test_m39_t4_what_do_i_do_with_him_is_about_the_client_of_the_previous_answer(access, tmp_path):
    t3 = _turn(access, "el primero, ¿por qué?", intent="causas", metrics=["Revenue"],
               perimeter={"filters": {"Master Client Level 1 Name": "DAIICHI SANKYO CO. LTD."}})  # fmt: skip
    res, _ = ask("¿y qué hago con él?", access, tmp_path, None, [t3])
    assert res.verified, res.meta["reasons"]
    assert res.meta["plan"]["intent"] == "acciones"
    assert "DAIICHI" in res.meta["plan"]["perimeter"]["filters"]["Master Client Level 1 Name"].upper()
    assert "30.070,65" not in res.answer_md  # not the close's priorities


@pytest.mark.data
def test_m16_t3_why_do_they_differ_shows_both_variants_and_where_each_one_is_used(access, tmp_path):
    t2 = _turn(access, "¿y en la variante Operations?", intent="valor", metrics=["Revenue B/(W) Plan Operations"])
    res, _ = ask("¿por qué difieren?", access, tmp_path, None, [t2])
    assert res.verified, res.meta["reasons"]
    for must in ("−5.372,28 k$", "−5.284,67 k$", "Summary", "SG", "estándar"):
        assert must in res.answer_md, must
