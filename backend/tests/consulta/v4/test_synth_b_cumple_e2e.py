"""Decisión del controller 2026-11-04 (ISSUE-062, P3 conv2 #4): «¿cuál de los dos cumple mejor?» is decided by the % against the
plan (attainment), never by size, on EVERY path. The translator path: a `comparar` that answers a «cumple» question and
whose winner rule is a LEVEL (or an absolute gap) is rejected (VC-03) and re-translated; a plan decided on the % stands.
Synthetic close: LS Revenue 800 vs plan 1.000 (-20 %), I&S 500 vs 450 (+11,11 %): LS is bigger, I&S meets the plan better."""

from __future__ import annotations

from app.agents.consulta.v4.ingress.normalize import normalize
from app.agents.consulta.v4.resolve.mentions import resolve
from app.agents.consulta.v4.resolve.signature import delexicalise, state_shape
from app.agents.consulta.v4.state.model import ConversationState, shown_step
from app.agents.consulta.v4.translate.backends import replay_key
from tests.consulta.v4.e2e_support import (
    REV,
    REV_PLAN_ABS,
    REV_PLAN_PCT,
    ask,
    data_access,
    make_engine,
    mention,
    q1,
    s,
)

OK = ("verified", "verified_with_assumption")
Q = "¿Y I&S, cuál de los dos cumple mejor?"


def _plan(by):  # the winner of a `comparar` follows its FIRST measure: lead with the one the verdict is decided by
    rest = [m for m in (REV, REV_PLAN_ABS, REV_PLAN_PCT) if m != by]
    return {"type": "patch", "ops": [{"op": "compare_with", "perimeter": mention("m1")},
                                     {"op": "set_measures", "measures": [by, *rest]},
                                     {"op": "set_order", "order": {"by": by, "dir": "desc"}, "limit": None}]}


def _seed(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "Revenue de LS contra el plan", q1(s(measures=[REV, REV_PLAN_ABS, REV_PLAN_PCT], perimeter=mention("m2"))))
    assert r.meta["outcome"] in OK, r.answer_md
    return eng, r


def _record_retry(eng, state, plan):
    lex = eng.lexicon()
    st = ConversationState.from_json(state)
    shape = state_shape(shown_step(st.focus.query).output, [a.name for a in shown_step(st.focus.query).group_by])
    d = delexicalise(resolve(normalize(Q, lex), lex), shape)
    eng.translator.record(replay_key(d.delex, d.signature + "|retry"), plan)


def test_a_cumple_question_decided_on_the_size_is_rejected_and_retranslated_on_the_pct(tools):
    eng, r = _seed(tools)
    _record_retry(eng, r.meta["state_json"], _plan(REV_PLAN_PCT))
    n = len(eng.translator.calls)
    r2 = ask(eng, Q, _plan(REV), state=r.meta["state_json"])  # the first plan: winner = the bigger Revenue (LS)
    assert len(eng.translator.calls) == n + 1, "ISSUE-081: led by the % at once, no rejection and no re-translation"
    assert r2.meta["outcome"] in OK, r2.answer_md
    assert "Va mejor Sub-CG = I&S" in r2.answer_md and "+11,11 %" in r2.answer_md, r2.answer_md


def test_a_cumple_question_decided_on_the_absolute_gap_is_rejected_too(tools):
    eng, r = _seed(tools)
    _record_retry(eng, r.meta["state_json"], _plan(REV_PLAN_PCT))
    n = len(eng.translator.calls)
    r2 = ask(eng, Q, _plan(REV_PLAN_ABS), state=r.meta["state_json"])  # the first plan decides by the absolute gap
    assert len(eng.translator.calls) == n + 1, "ISSUE-081: led by the % at once, no rejection and no re-translation"
    assert "Va mejor Sub-CG = LS" not in r2.answer_md and "Va mejor Sub-CG = I&S" in r2.answer_md, r2.answer_md


def test_a_cumple_question_decided_on_the_pct_is_answered_without_a_retry(tools):
    eng, r = _seed(tools)
    n = len(eng.translator.calls)
    r2 = ask(eng, Q, _plan(REV_PLAN_PCT), state=r.meta["state_json"])
    assert r2.meta["outcome"] in OK and "Va mejor Sub-CG = I&S" in r2.answer_md, r2.answer_md
    assert len(eng.translator.calls) == n + 1


def test_a_plain_better_or_worse_question_is_not_touched_by_the_rule(tools):
    eng, r = _seed(tools)
    r2 = ask(eng, "¿Y I&S, cuál de los dos va mejor?", _plan(REV), state=r.meta["state_json"])
    assert r2.meta["outcome"] in OK, r2.answer_md  # no «cumple»: the user may mean the bigger one
