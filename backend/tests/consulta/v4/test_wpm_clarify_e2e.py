"""Trait 5 end to end on the synthetic close: a follow-up with a missing or ambiguous referent is ASKED about, with no
model call and no figure; K61's «El que más tiene» then resolves the pending clarification."""

from __future__ import annotations

from tests.consulta.v4.e2e_support import REV, ask, data_access, make_engine, mention, q1, s

OK = ("verified", "verified_with_assumption")


def _first(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "Revenue de LS", q1(s(measures=[REV], perimeter=mention("m2"))))
    return eng, r


def _follow(eng, prev, text):
    n = len(eng.translator.calls)
    r = ask(eng, text, state=prev.meta["state_json"])
    assert len(eng.translator.calls) == n, "no LLM call"
    return r


def test_k22_3_the_other_big_one_is_asked_not_guessed(tools):
    eng, r = _first(tools)
    r = _follow(eng, r, "¿Y el otro grande?")
    assert r.meta["outcome"] == "clarify" and r.meta["path"] == "recognizer"
    assert "el otro" in r.answer_md.lower() and "k$" not in r.answer_md


def test_k61_the_best_is_asked_and_the_one_that_has_most_resolves_it(tools):
    eng, r = _first(tools)
    r = _follow(eng, r, "¿Y el mejor?")
    assert r.meta["outcome"] == "clarify" and [o["id"] for o in r.meta["clarify_options"]] == ["mas", "menos"]
    r = _follow(eng, r, "El que más tiene.")
    assert r.meta["path"] == "pending" and r.meta["outcome"] in OK, r.answer_md
    assert "CLIENT-A" in r.answer_md and "CLIENT-B" not in r.answer_md  # one client, as asked
    r = _follow(eng, r, "¿Y sin ellos?")  # «them» has no referent in a one-client answer
    assert r.meta["outcome"] == "clarify" and r.meta["path"] == "recognizer"
