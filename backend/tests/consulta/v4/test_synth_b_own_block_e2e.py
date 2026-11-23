"""Decisión del controller 2026-11-04 (ISSUE-065, synthetic user P2): «mi bloque / mis clientes» is the user's block from the
user store (the request's `_user_blocks`, set server-side from `blocks_of(current_user)`).
- one block: applied and said in the FIRST line («En tu bloque NS»);
- none or several: ONE question «¿De qué bloque?», the blocks as options, the pick remembered for the conversation;
- never the whole close for «mis …». Synthetic close: block NS = Sub-Ind LS (Revenue 800), block JC = I&S (500)."""

from __future__ import annotations

from app.agents.consulta.v4.ingress.mine import block_named, rewrite_mine, says_mine
from tests.consulta.v4.e2e_support import REV, ask, data_access, make_engine, mention, q1, record, s

OK = ("verified", "verified_with_assumption")
ASK = "¿Cuánto revenue tengo en mis clientes?"
REWRITTEN = "¿Cuánto revenue tengo en los clientes del bloque NS?"
PLAN = q1(s(measures=[REV], perimeter=mention("m3")))  # m1 = Revenue, m2 = «clientes» (axis word), m3 = «bloque NS»


def _first(r):
    return r.answer_md.strip().splitlines()[0]


def _opts(r):
    return [o["id"] for o in r.meta["clarify_options"]]


def _mine(eng, question, rewritten, plan, state=None, **ctx):
    """The translator is keyed by the question the engine ends up reading (the rewritten one)."""
    record(eng, rewritten, plan, state)
    return ask(eng, question, state=state, **ctx)


# ------------------------------------------------------------------ the reader
def test_the_possessive_is_recognised_and_a_named_block_is_not_overridden():
    assert says_mine("¿Cuánto revenue tengo en mis clientes?") and says_mine("mi bloque") and not says_mine("Missing Rev")
    assert block_named("mis clientes de NS", ("NS", "JC")) and not block_named("mis clientes", ("NS", "JC"))


def test_the_rewrite_names_the_block_after_the_noun_it_belongs_to():
    assert rewrite_mine("¿Cuánto revenue tengo en mis clientes?", "NS") == "¿Cuánto revenue tengo en los clientes del bloque NS?"
    assert rewrite_mine("mis tres mayores clientes por revenue", "NS") == "los tres mayores clientes del bloque NS por revenue"
    assert rewrite_mine("¿cómo va mi bloque?", "NS") == "¿cómo va el bloque NS?"
    assert rewrite_mine("¿y mi mayor cliente?", "NS") == "¿y el mayor cliente del bloque NS?"


# ------------------------------------------------------------------ one block
def test_one_block_is_applied_and_said_in_the_first_line(tools):
    eng = make_engine(data_access(tools))
    r = _mine(eng, ASK, REWRITTEN, PLAN, _user_blocks=["NS"])
    assert r.meta["outcome"] in OK, r.answer_md
    assert "En tu bloque NS" in _first(r), r.answer_md
    assert "800,00" in r.answer_md and "2.350" not in r.answer_md  # NS = LS; never the whole close


# ------------------------------------------------------------------ several blocks / none
def test_several_blocks_are_asked_once_and_the_pick_is_remembered(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, ASK, _user_blocks=["NS", "JC"])
    assert r.meta["outcome"] == "clarify" and not r.verified and _opts(r) == ["NS", "JC"]
    assert "¿De qué bloque?" in r.answer_md and len(eng.translator.calls) == 0
    record(eng, REWRITTEN, PLAN, r.meta["state_json"])
    r2 = ask(eng, "NS", state=r.meta["state_json"], _user_blocks=["NS", "JC"])
    assert r2.meta["outcome"] in OK and "En tu bloque NS" in _first(r2) and "800,00" in r2.answer_md, r2.answer_md
    # the next «mis …» in the conversation does not ask again
    plan = q1(s(measures=[REV], perimeter=mention("m1")))  # «¿Y los clientes del bloque NS?»: m1 = bloque NS
    again = _mine(eng, "¿Y mis clientes?", "¿Y los clientes del bloque NS?", plan, r2.meta["state_json"], _user_blocks=["NS", "JC"])
    assert again.meta["outcome"] != "clarify" and "En tu bloque NS" in _first(again), again.answer_md


def test_the_pick_can_be_an_ordinal_or_a_click(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, ASK, _user_blocks=["NS", "JC"])
    rew = REWRITTEN.replace("NS", "JC")
    record(eng, rew, q1(s(measures=[REV], perimeter=mention("m3"))), r.meta["state_json"])
    r2 = ask(eng, "la segunda", state=r.meta["state_json"], _user_blocks=["NS", "JC"])
    assert r2.meta["outcome"] in OK and "En tu bloque JC" in _first(r2) and "500,00" in r2.answer_md, r2.answer_md


def test_without_a_block_every_block_is_offered_and_the_close_is_never_answered(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, ASK)  # no `_user_blocks` at all: nothing to resolve «mis» against
    assert r.meta["outcome"] == "clarify" and not r.verified
    assert _opts(r) == ["NS", "JMP", "AM", "AG", "BP", "JC", "MO"]
    assert "2.350" not in r.answer_md and len(eng.translator.calls) == 0


# ------------------------------------------------------------------ what the user says wins
def test_a_block_the_user_names_is_not_overridden(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "¿Cuánto revenue tengo en mis clientes de NS?", q1(s(measures=[REV], perimeter=mention("m3"))), _user_blocks=["JC"])
    assert r.meta["outcome"] != "clarify" and "en tu bloque" not in r.answer_md.lower(), r.answer_md
