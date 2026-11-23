"""«¿Qué forecast tiene X para el Q3?» is a «sin fuente» on a topic, but X is still the subject: «¿Y su revenue de este mes?»
asks for X's Revenue, and «¿Y contra plan?» then compares it (cset K65). The no-source turn kept no perimeter, so the
follow-up asked «¿de qué perímetro?» and the next one was a bare follow-up with nothing to refer to."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.translate.backends import ReplayMiss
from tests.consulta.v4.e2e_support import ask, data_access, make_engine

OK = ("verified", "verified_with_assumption")


def test_the_entity_of_a_no_source_question_is_the_subject_of_the_next_one(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "¿Qué forecast tiene CLIENT-A para el Q3?")
    assert r.meta["outcome"] == "honest_no" and r.meta["path"] == "recognizer", r.answer_md
    calls = len(eng.translator.calls)
    r = ask(eng, "¿Y su revenue de este mes?", state=r.meta["state_json"])
    assert r.meta["path"] == "recognizer" and len(eng.translator.calls) == calls, r.answer_md
    assert r.meta["outcome"] in OK and "CLIENT-A" in r.answer_md and "Revenue" in r.answer_md, r.answer_md
    r = ask(eng, "¿Y contra plan?", state=r.meta["state_json"])
    assert r.meta["path"] == "recognizer" and len(eng.translator.calls) == calls, r.answer_md
    assert r.meta["outcome"] in OK and "frente a plan" in r.answer_md, r.answer_md


def test_a_no_source_question_with_no_entity_still_has_nothing_to_refer_to(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "¿Qué forecast hay para el Q3?")
    assert r.meta["outcome"] == "honest_no", r.answer_md
    with pytest.raises(ReplayMiss):  # the translator is asked: nothing here names a subject
        ask(eng, "¿Y su revenue de este mes?", state=r.meta["state_json"])
