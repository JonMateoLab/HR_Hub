"""Cset K29#1 (ISSUE-078): with no data focus, «¿Y ese cliente en Sales?» points at an entity nobody named. The tool asks ONE
short, specific question («¿De qué cliente?»; bloque / Sub-CG alike), never the generic KPI menu and never an invented
candidate; the user's reply is read inside the held question, so the rest of it («en Sales») is answered for that entity."""

from __future__ import annotations

import pytest

from tests.consulta.v4.e2e_support import ask, data_access, make_engine, mention, q1, record, s

OK = ("verified", "verified_with_assumption")
MENU = ("¿Qué quieres ver?", "Resumen del cierre", "¿De qué perímetro quieres el dato?")


@pytest.mark.parametrize(
    ("q", "kind"),
    [("¿Y ese cliente en Sales?", "cliente"), ("y ese cliente en sales", "cliente"), ("¿Y ese bloque en Revenue?", "bloque"),
     ("¿Y esa Sub-CG en Sales?", "Sub-CG")],
)
def test_an_entity_reference_with_no_focus_asks_which_one(tools, q, kind):
    eng = make_engine(data_access(tools))
    r = ask(eng, q)
    assert r.meta["outcome"] == "clarify" and not eng.translator.calls, (r.meta["outcome"], r.answer_md)
    assert f"¿De qué {kind}?" in r.answer_md, r.answer_md
    assert not any(m in r.answer_md for m in MENU), r.answer_md
    assert not r.meta.get("clarify_options"), r.meta.get("clarify_options")  # nothing to offer: no candidate is invented


def test_the_reply_answers_the_rest_of_the_question_for_that_client(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "¿Y ese cliente en Sales?")
    plan = q1(s(measures=[{"key": "Sales"}], perimeter=mention("m1")))  # what the translator reads from the REWRITTEN question
    record(eng, "¿Y CLIENT-A en Sales?", plan, r.meta["state_json"])
    w = ask(eng, "CLIENT-A", state=r.meta["state_json"])
    assert w.meta["outcome"] in OK and not w.error, (w.meta["outcome"], w.answer_md)
    assert "CLIENT-A" in w.answer_md and "Sales" in w.answer_md and not any(m in w.answer_md for m in MENU), w.answer_md


def test_the_reply_names_a_block(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "¿Y ese bloque en Revenue?")
    plan = q1(s(measures=[{"key": "Revenue"}], perimeter=mention("m1")))
    record(eng, "¿Y el bloque NS en Revenue?", plan, r.meta["state_json"])
    w = ask(eng, "NS", state=r.meta["state_json"])
    assert w.meta["outcome"] in OK and "NS" in w.answer_md and "Revenue" in w.answer_md, w.answer_md
