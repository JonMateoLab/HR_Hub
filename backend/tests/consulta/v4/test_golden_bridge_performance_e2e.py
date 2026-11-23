"""Golden G11 (root cause): «¿cuánto es rendimiento y cuánto pequeñas cuentas?» got the small-accounts line of the bridge and never the
other half. The bridge already computes it (the deviation without the small accounts, at displayed precision, ADR-0018) and dropped
it. When the small accounts are a step of the bridge, the answer says what is left without them."""

from __future__ import annotations

import pytest

from tests.consulta.v4.e2e_support import REV_PLAN_ABS, ask, data_access, make_engine, q1, s

OK = ("verified", "verified_with_assumption")
SUB_CG = {"kind": "dim", "name": "Sub-CG"}


@pytest.mark.parametrize(
    "question",
    [
        "¿Qué explica la desviación de Revenue frente al plan?",
        "Puente de Revenue contra plan",
    ],
)
def test_a_bridge_with_small_accounts_states_the_rest_without_them(tools, question):
    eng = make_engine(data_access(tools))
    r = ask(eng, question, q1(s("puente", measures=[REV_PLAN_ABS], group_by=[SUB_CG])))
    assert r.meta["outcome"] in OK, r.answer_md
    # synthetic close: total deviation -400, small accounts -350 -> -50 without them
    assert "pequeñas cuentas −350,00 k$" in r.answer_md, r.answer_md
    assert "Sin las pequeñas cuentas, el rendimiento es −50,00 k$" in r.answer_md, r.answer_md


def test_a_bridge_that_has_no_small_accounts_adds_no_line(tools):
    eng = make_engine(data_access(tools))
    from tests.consulta.v4.e2e_support import mention

    r = ask(
        eng,
        "Puente de Revenue vs plan en LS",
        q1(s("puente", measures=[REV_PLAN_ABS], group_by=[SUB_CG], perimeter=mention("m4"))),
    )
    if r.meta["outcome"] in OK:
        assert "rendimiento" not in r.answer_md, r.answer_md


def test_the_two_step_answer_to_the_split_question_states_both_halves(tools):
    """The plan the translator wrote for «¿cuánto es rendimiento y cuánto pequeñas cuentas?»: the close, then the small accounts."""
    from app.agents.consulta.v4.ingress.normalize import normalize
    from app.agents.consulta.v4.resolve.mentions import resolve
    from tests.consulta.v4.e2e_support import mention

    eng = make_engine(data_access(tools))
    q = "Explica la desviación de Revenue vs plan: ¿cuánto es rendimiento y cuánto pequeñas cuentas?"
    lex = eng.lexicon()
    mid = next(m.id for m in resolve(normalize(q, lex), lex).mentions if m.type == "set")
    plan = q1(
        s("puente", measures=[REV_PLAN_ABS], group_by=[SUB_CG]),
        s("puente", "s2", measures=[REV_PLAN_ABS], group_by=[SUB_CG], perimeter=mention(mid)),
        show=["s1", "s2"],
    )
    r = ask(eng, q, plan)
    assert r.meta["outcome"] in OK, r.answer_md
    assert "Sin las pequeñas cuentas, el rendimiento es −50,00 k$" in r.answer_md, r.answer_md
    assert r.answer_md.count("el rendimiento es") == 1, (
        r.answer_md
    )  # the small-accounts-only step has no «rest»
