"""After «¿a cuál te refieres?» the user may name something the options did not offer («Me refiero al cliente X»). It is
not a pick (a loose word match on an option id used to take one and the verifier then rejected the unused mention: cset K60#2):
it is the first option's figure over the entity named."""

from __future__ import annotations

from tests.consulta.v4.e2e_support import REV, ask, data_access, make_engine, mention, q1, s

OK = ("verified", "verified_with_assumption")


def _asked(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "Revenue de JC", q1(s(measures=[REV], perimeter=mention("m2"))))
    assert r.meta["outcome"] in OK, r.answer_md
    n = len(eng.translator.calls)
    r = ask(eng, "¿Y ahora LS?", state=r.meta["state_json"])
    assert r.meta["outcome"] == "clarify" and len(eng.translator.calls) == n, r.answer_md
    return eng, r


def test_naming_an_entity_the_options_did_not_offer_answers_over_it(tools):
    eng, r = _asked(tools)
    n = len(eng.translator.calls)
    r = ask(eng, "Me refiero a CLIENT-A.", state=r.meta["state_json"])
    assert len(eng.translator.calls) == n and r.meta["path"] == "pending", r.answer_md
    assert r.meta["outcome"] in OK and "CLIENT-A" in r.answer_md and "Revenue" in r.answer_md, r.answer_md


def test_an_option_is_still_picked_by_its_ordinal(tools):
    eng, r = _asked(tools)
    r = ask(eng, "La segunda.", state=r.meta["state_json"])
    assert r.meta["path"] == "pending" and r.meta["outcome"] in OK, r.answer_md
