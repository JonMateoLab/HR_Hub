"""A clarification the user tried to answer and the answer FAILED stays open: the next follow-up is not run on the focus the
user was leaving (K60: «me refiero al cluster X» failed, then «¿y el margen?» answered about the old client, verified)."""

from __future__ import annotations

import copy
from types import SimpleNamespace

from app.agents.consulta.v4.pipeline import UNRESOLVED, V3Engine
from app.agents.consulta.v4.state.model import ConversationState
from tests.consulta.v4.e2e_support import REV, ask, data_access, make_engine, mention, q1, s


def test_a_failed_reply_to_a_clarification_keeps_it_open(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "Revenue de LS", q1(s(measures=[REV], perimeter=mention("m2"))))
    r = ask(eng, "¿Y el mejor?", state=r.meta["state_json"])
    st = ConversationState.model_validate(r.meta["state_json"])
    assert st.pending is not None
    t = SimpleNamespace(state=st, path="pending")
    nxt = V3Engine._transition(eng, t, SimpleNamespace(outcome="failed"), object(), object(), None, (), None)
    assert nxt.pending is not None and nxt.pending.slot == UNRESOLVED and nxt.pending.options == st.pending.options
    t2 = SimpleNamespace(state=st, path="recognizer")  # a failure that was not a reply to the clarification
    assert V3Engine._transition(eng, t2, SimpleNamespace(outcome="failed"), object(), object(), None, (), None).pending is None


def test_a_follow_up_after_an_unresolved_clarification_asks_again_and_never_answers_on_the_old_focus(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "Revenue de LS", q1(s(measures=[REV], perimeter=mention("m2"))))
    r = ask(eng, "¿Y el mejor?", state=r.meta["state_json"])
    state = copy.deepcopy(r.meta["state_json"])
    state["pending"]["slot"] = UNRESOLVED
    n = len(eng.translator.calls)
    r2 = ask(eng, "¿Y el margen?", state=state)
    assert len(eng.translator.calls) == n and r2.meta["outcome"] == "clarify", r2.answer_md
    assert "CCI%" not in r2.answer_md.split("¿Cuál")[0] and r2.meta["clarify_options"]
