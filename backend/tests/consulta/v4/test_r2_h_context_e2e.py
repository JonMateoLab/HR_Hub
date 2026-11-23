"""ISSUE-085 (synthetic users round 2, P2 conv4 t2 / conv5 t4): the reference carries the WRONG context after an answer.
a) «compara mi bloque con JC» after a list: «mi bloque» is the user's block (NS), the other block named beside it is the other side
b) «ese cliente en total, su revenue y sales» after a single client: that client, whole close, no list of other clients
Synthetic close (invented names): block NS = Sub-Ind LS (Revenue 800), block JC = I&S (500); CLIENT-A / CLIENT-B inside LS."""

from __future__ import annotations

from app.agents.consulta.v4.ingress.mine import block_named, owns_block, rewrite_mine
from tests.consulta.v4.e2e_support import (
    REV,
    REV_PLAN_ABS,
    ask,
    data_access,
    make_engine,
    mention,
    q1,
    record,
    s,
)

OK = ("verified", "verified_with_assumption")
SUBCG = [{"kind": "dim", "name": "Sub-CG"}]


def test_the_own_block_phrase_is_told_apart_from_a_named_block():
    members = ("NS", "JC")
    assert owns_block("compara mi bloque con JC", members) and owns_block("¿cómo va mi cartera?", members)
    assert not owns_block("mis clientes de NS", members) and not owns_block("como va mi cartera JC", members)
    assert block_named("compara mi bloque con JC", ("NS", "JC"))
    assert rewrite_mine("compara mi bloque con JC", "NS") == "compara el bloque NS con JC"


def test_a_compare_my_block_with_another_after_a_list_reads_my_block_not_the_rows(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "Los dos Sub-CG con más revenue frente al plan",
            q1(s("ranking", measures=[REV, REV_PLAN_ABS], group_by=SUBCG, order={"by": REV, "dir": "desc"}, limit=2)),
            _user_blocks=["NS"])
    assert r.meta["outcome"] in OK, r.answer_md
    plan = q1(s("comparar", measures=[REV], sides={"perimeters": [mention("m2"), mention("m3")], "winner": "none"}))
    record(eng, "compara el bloque NS con JC en revenue", plan, r.meta["state_json"])
    r2 = ask(eng, "compara mi bloque con JC en revenue", state=r.meta["state_json"], _user_blocks=["NS"])
    assert r2.meta["outcome"] in OK, r2.answer_md
    assert "En tu bloque NS" in r2.answer_md.splitlines()[0] and "800,00" in r2.answer_md and "500,00" in r2.answer_md, r2.answer_md


def test_that_client_in_total_after_a_single_client_is_that_client_with_its_figures(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "Revenue de CLIENT-A", q1(s(measures=[REV], perimeter=mention("m2"))))
    assert r.meta["outcome"] in OK and "CLIENT-A" in r.answer_md, r.answer_md
    n = len(eng.translator.calls)
    r2 = ask(eng, "y ese cliente en total, su revenue y sales?", state=r.meta["state_json"])
    assert len(eng.translator.calls) == n, "deterministic: no LLM"
    assert r2.meta["outcome"] in OK, r2.answer_md
    assert "CLIENT-A" in r2.answer_md and "CLIENT-B" not in r2.answer_md and "Sales" in r2.answer_md, r2.answer_md


def test_that_client_in_total_drops_the_block_not_the_client(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "Revenue de CLIENT-A en LS", q1(s(measures=[REV], perimeter={"op": "intersect", "args": [mention("m2"), mention("m3")]})))
    assert r.meta["outcome"] in OK and "LS" in r.answer_md, r.answer_md
    r2 = ask(eng, "y ese cliente en total, su revenue y sales?", state=r.meta["state_json"])
    assert r2.meta["outcome"] in OK, r2.answer_md
    assert "CLIENT-A" in r2.answer_md and "Sub-CG = LS" not in r2.answer_md.split("*Perímetro:")[1], r2.answer_md
