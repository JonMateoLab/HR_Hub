"""Decision of the controller 2026-11-05 (quinta tanda, D-ACTION, ISSUE-171): «¿qué debería perseguir?» / «¿qué persigo?» is answered with ENGINE FIGURES only:
the clients with the most Missing Revenues to claim and the largest negative gaps against plan, each with its owner block, under the header
«Para perseguir: Missing Rev y mayores desviaciones». No advice prose. The recogniser answers it with no translator; a question that carries
a metric or another question («dónde se me escapa el plan … y qué debería perseguir») still goes to the translator. Synthetic close."""

from __future__ import annotations

import pytest

from tests.consulta.v4.e2e_support import ask, data_access, make_engine

OK = ("verified", "verified_with_assumption")
PHRASES = ["¿Qué debería perseguir?", "¿qué persigo?", "¿Qué debo perseguir esta semana?", "¿Qué tengo que perseguir?", "qué perseguimos"]


@pytest.mark.parametrize("q", PHRASES)
def test_a_chase_question_is_answered_by_the_engine_without_the_translator(tools, q):
    eng = make_engine(data_access(tools))
    r = ask(eng, q)
    assert not eng.translator.calls, r.answer_md
    assert r.meta["outcome"] in OK, r.answer_md
    assert r.answer_md.startswith("Para perseguir: Missing Rev y mayores desviaciones"), r.answer_md


def test_it_lists_missing_rev_and_negative_gaps_with_their_owner_and_no_advice(tools):
    r = ask(make_engine(data_access(tools)), "¿Qué debería perseguir?")
    text = r.answer_md
    assert "Missing Rev" in text and "Mayores desviaciones" in text, text
    assert "Qué hacer" not in text and "Alertas" not in text, text
    items = [ln for ln in text.splitlines() if ln.startswith("- ")]
    assert items and all("(" in ln and ")" in ln and "k$" in ln for ln in items), items  # label (owner): figure
    gaps = [ln for ln in items if "desv" in ln.lower() or "−" in ln]
    assert all("+" not in ln.split(":")[-1] for ln in gaps), gaps  # no positive gap is a thing to chase


@pytest.mark.parametrize("q", ["¿Qué hago esta semana?", "Revenue de LS"])
def test_the_to_do_question_and_other_questions_are_not_taken(tools, q):
    eng = make_engine(data_access(tools))
    try:
        r = ask(eng, q)
    except Exception:  # a replay miss: the translator was reached, so it was not the chase recogniser
        return
    assert not r.answer_md.startswith("Para perseguir"), r.answer_md
