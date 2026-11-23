"""Trait 4 end to end on the synthetic close: K29 (that client), K31 (its three largest clients), K48 (weight)."""

from __future__ import annotations

from tests.consulta.v4.e2e_support import (
    CLIENT,
    REV,
    REV_PLAN_PCT,
    ask,
    data_access,
    make_engine,
    mention,
    q1,
    s,
)

OK = ("verified", "verified_with_assumption")


def recognised(eng, prev, text):
    calls = len(eng.translator.calls)
    r = ask(eng, text, state=prev.meta["state_json"])
    bad = {k: v for k, v in r.meta["verifier"]["checks"].items() if v == "fail"}
    assert r.meta["path"] == "recognizer" and len(eng.translator.calls) == calls, (text, r.answer_md)
    assert r.meta["outcome"] in OK and not bad, (text, r.answer_md, bad)
    return r


def test_k29_that_client_then_its_backlog_then_its_missing_rev(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "Los 1 clientes más grandes de JC por revenue",
            q1(s("ranking", measures=[REV], perimeter=mention("m1"), group_by=[{"kind": "dim", "name": CLIENT}],
                 order={"by": REV, "dir": "desc"}, limit=1)))  # fmt: skip
    assert r.meta["outcome"] in OK, r.answer_md
    r = recognised(eng, r, "¿Y ese cliente en Sales?")
    assert "Sales de" in r.answer_md and "JC" in r.answer_md
    r = recognised(eng, r, "¿Y su backlog?")
    assert "Backlog" in r.answer_md and "JC" in r.answer_md
    # the synthetic close has Missing Rev only under LS; THAT client has P&L rows (decisión del controller 2026-11-04, qset2 S142):
    # a real 0 with its reason («no hay partidas»), about that client, not «no tiene filas»
    r = ask(eng, "¿Y cuánto missing rev tiene?", state=r.meta["state_json"])
    assert r.meta["path"] == "recognizer" and r.meta["outcome"] in OK
    assert "0,00 k$" in r.answer_md and "No hay partidas de Missing Revenues" in r.answer_md
    assert "CLIENT-A" in r.answer_md and "JC" in r.answer_md


def test_k31_its_three_largest_clients_not_the_clients_with_a_plan_threshold(tools):
    eng = make_engine(data_access(tools))
    plan = q1(s("ranking", measures=[REV_PLAN_PCT], group_by=[{"kind": "dim", "name": "Sub-CG"}],
                order={"by": REV_PLAN_PCT, "dir": "desc"}, limit=2))  # fmt: skip
    r = ask(eng, "Los 2 Sub-CG más flojos vs plan en % de revenue", plan)
    assert r.meta["outcome"] in OK, r.answer_md
    r = recognised(eng, r, "¿Y sus dos mayores clientes?")
    assert "CLIENT-" in r.answer_md and "Revenue Plan" not in r.answer_md
