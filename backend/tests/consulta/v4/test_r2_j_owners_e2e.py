"""Decisión del controller 2026-11-04 (ISSUE-089): «¿a quién le pido cuentas?» with NO data focus (first question, or nothing shown)
asks «¿De qué perímetro? (un bloque, un Sub-CG o un cliente)» and says the close has block codes, not people's names. The reply
(a perimeter) is read inside the held question and answered as the owners of that perimeter. With a focus, ISSUE-086 stays."""

from __future__ import annotations

import pytest

from tests.consulta.v4.e2e_support import ask, data_access, make_engine, q1, s

OK = ("verified", "verified_with_assumption")
ASK = "¿De qué perímetro? (un bloque, un Sub-CG o un cliente)"
NO_NAMES = "códigos de bloque, no nombres de personas"


@pytest.mark.parametrize("q", ["¿a quién le pido cuentas?", "a quien le pido cuentas", "¿A quién le reclamo cuentas de esto?",
                               "¿quién lleva esto?"])  # fmt: skip
def test_who_to_hold_accountable_with_no_focus_asks_which_perimeter(tools, q):
    eng = make_engine(data_access(tools))
    r = ask(eng, q)
    assert r.meta["outcome"] == "clarify" and not eng.translator.calls, (r.meta["outcome"], r.answer_md)
    assert ASK in r.answer_md and NO_NAMES in r.answer_md, r.answer_md
    assert "k$" not in r.answer_md and not r.meta.get("clarify_options")


def test_the_reply_names_a_block_and_gets_the_owners_of_it(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "¿a quién le pido cuentas?")
    w = ask(eng, "NS", state=r.meta["state_json"])
    assert w.meta["outcome"] in OK and not w.error, (w.meta["outcome"], w.answer_md)
    assert w.meta["path"] == "recognizer" and not eng.translator.calls, w.meta["path"]
    assert "NS" in w.answer_md and "responsable" in w.answer_md and "solo trae códigos de bloque, no nombres" in w.answer_md, w.answer_md
    assert "k$" not in w.answer_md and ASK not in w.answer_md


def test_the_reply_names_a_sub_cg_with_its_noun(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "¿a quién le pido cuentas?")
    w = ask(eng, "el Sub-CG LS", state=r.meta["state_json"])
    assert w.meta["outcome"] in OK and "LS" in w.answer_md and "responsable" in w.answer_md, w.answer_md
    assert ASK not in w.answer_md


def test_a_perimeter_in_the_question_is_answered_directly(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "¿a quién le pido cuentas del bloque NS?")
    assert r.meta["outcome"] in OK and "responsable" in r.answer_md and ASK not in r.answer_md, r.answer_md


def test_with_a_focus_the_owners_of_its_items_are_answered_as_before(tools):
    eng = make_engine(data_access(tools))
    plan = q1(s("ranking", measures=[{"key": "Revenue", "vs": {"base": "plan", "form": "abs"}}],
                group_by=[{"kind": "dim", "name": "Sub-CG"}], order={"by": {"key": "Revenue", "vs": {"base": "plan", "form": "abs"}}, "dir": "asc"}, limit=3))  # fmt: skip
    first = ask(eng, "los 3 Sub-CG con peor Revenue frente a plan", plan)
    assert first.meta["outcome"] in OK, first.answer_md
    r = ask(eng, "¿a quién le pido cuentas por el gap de Revenue?", state=first.meta["state_json"])
    assert ASK not in r.answer_md and "no trae nombres de personas" in r.answer_md, r.answer_md
