"""Round 5 (qset 2026-10-29), WRONG-VERIFIED M03.T3/T4: «¿y el segundo?» after a top-5 answered the top 2 again, so «ese cliente»
was the first one (AIRBUS) instead of the second (El Corte Inglés).

TRACE: REQ FR-11 (TDS §7); ADR-0025; qset round 5 (M03)
"""

from __future__ import annotations

import pytest

from app.agents.consulta.v2 import followup as FU
from app.agents.consulta.v2.adapter import EngineDataAccess
from app.analysis.contracts import Plan
from tests.consulta.v2_bank import ask


@pytest.fixture(scope="module")
def access(real_tools):
    return EngineDataAccess(real_tools)


@pytest.mark.parametrize("q", ["¿y el segundo?", "el tercero", "¿y la quinta?", "¿y el último?", "¿cuál es el segundo?"])
def test_ordinal_shapes(q):
    assert FU._ORDINAL_FU.match(q)


@pytest.mark.parametrize("q", ["¿y el segundo trimestre?", "segundo cliente por Revenue", "¿y el mejor?"])
def test_ordinal_is_only_the_bare_pick(q):
    assert not FU._ORDINAL_FU.match(q)


@pytest.mark.data
def test_m03_the_second_of_the_top_is_that_client_alone_and_the_next_turn_keeps_it(access, tmp_path):
    top = Plan.model_validate({"intent": "ranking_desviacion", "metrics": ["Revenue"], "group_by": ["Master Client Level 1 Name"],
                               "n": 5, "order": "desc", "perimeter": {"filters": {}}}).model_dump()  # fmt: skip
    hist = [("top 5 clientes por revenue", "x", top)]
    bad = {"intent": "ranking_desviacion", "metrics": ["Revenue"], "group_by": ["Master Client Level 1 Name"], "n": 2, "order": "desc", "perimeter": {"filters": {}}}
    res, _ = ask("¿y el segundo?", access, tmp_path, bad, hist)
    assert res.verified, res.meta["reasons"]
    assert "CORTE INGLES" in res.answer_md and "AIRBUS" not in res.answer_md and "5.002,01" in res.answer_md
    hist2 = [*hist, ("¿y el segundo?", res.answer_md, res.meta["plan"])]
    client = res.meta["plan"]["perimeter"]["filters"]["Master Client Level 1 Name"]
    assert "CORTE INGLES" in client
    plan3 = {"intent": "valor", "metrics": ["Revenue", "Revenue Plan", "Revenue B/(W) Plan"], "perimeter": {"filters": {"Master Client Level 1 Name": client}}}
    res3, _ = ask("¿cómo va ese cliente frente al plan?", access, tmp_path, plan3, hist2)
    assert res3.verified and "CORTE INGLES" in res3.answer_md.upper() and "AIRBUS" not in res3.answer_md
    wrong = {**plan3, "perimeter": {"filters": {"Master Client Level 1 Name": "AIRBUS GROUP"}}}  # the first of the list: not the referent
    res_w, _ = ask("¿cómo va ese cliente frente al plan?", access, tmp_path, wrong, hist2)
    assert not (res_w.verified and "AIRBUS" in res_w.answer_md)
