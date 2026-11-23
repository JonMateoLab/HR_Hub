"""D-AMBIG 2 on the REAL close (controller 2026-11-05, ISSUE-154..157): the shapes of the qset2 / cset-design turns that flipped to an
over-eager ask now ANSWER with the usual reading, declared, or say «sin fuente»; Cluster against MM-Cluster still asks. The figure
of each answer is the one the explicit reading gives (the same engine, the dimension said), never a number written in the test."""

from __future__ import annotations

import re

import pytest

from app.agents.consulta.v4.ingress.normalize import normalize
from app.agents.consulta.v4.resolve.mentions import resolve
from app.agents.consulta.v4.translate.backends import ReplayMiss
from tests.consulta.v4.e2e_support import REV, ask, data_access, make_engine, mention, q1, s

pytestmark = pytest.mark.data


def _asked(r) -> bool:
    return r.meta.get("outcome") == "clarify" and bool(re.search(r"¿«[^»]+» como ", r.answer_md))


def _answer(real_tools, question):
    """The turn as the translator would answer it: Revenue over the name's mention, bound without a reading."""
    eng = make_engine(data_access(real_tools))
    lex = eng.lexicon()
    t = resolve(normalize(question, lex), lex)
    m = next(x for x in t.mentions if x.type in ("dim_value", "client", "block", "set") and not x.weak)
    return ask(eng, question, q1(s(measures=[REV], perimeter=mention(m.id))))


def _figure(r) -> str:
    return re.search(r"-?\d[\d.]*,\d{2} k\$", r.answer_md).group(0)


# the flipped shapes. A block code is the block only (ISSUE-155: no Portfolio twin), so it has nothing to declare.
BLOCKS = ["AG revenue", "revenue de JMP", "Revenue de BP", "Revenue de MO"]
# (question, the note, the dimension and the whole value the note says it used: asked by that whole value the name has one reading)
DECLARED = [
    ("Revenue de Sonae", "Leído como cliente SONAE GROUP; también existe el Sub-Ind Sonae.", "Master Client Level 1 Name", "SONAE GROUP"),
    ("Revenue de FCC", "Leído como cliente FCC, S.A.; también existe el Sub-Ind FCC.", "Master Client Level 1 Name", "FCC, S.A."),
]


@pytest.mark.parametrize("question", BLOCKS)
def test_a_block_code_answers_as_the_block(real_tools, question):
    r = _answer(real_tools, question)
    assert not _asked(r) and r.meta["outcome"] in ("verified", "verified_with_assumption"), r.answer_md
    assert "Responsable " in r.answer_md and "Portfolio" not in r.answer_md, r.answer_md


@pytest.mark.parametrize(("question", "note", "dim", "value"), DECLARED)
def test_a_name_in_two_dimensions_answers_with_the_declared_usual_reading(real_tools, question, note, dim, value):
    r = _answer(real_tools, question)
    assert not _asked(r) and r.meta["outcome"] in ("verified", "verified_with_assumption"), r.answer_md
    assert note in r.answer_md, r.answer_md
    assert _figure(r) == _figure(_answer(real_tools, f"Revenue de {value}")), r.answer_md  # the figure of the reading it says it used


@pytest.mark.parametrize("question", ["desviación de Portugal", "A&D de margen", "IE (industrial equipment)", "Revenue de IE (industrial equipment)"])
def test_the_other_flipped_shapes_reach_the_translator_not_a_question(real_tools, question):
    try:
        r = ask(make_engine(data_access(real_tools)), question)
    except ReplayMiss:
        return
    assert not _asked(r), r.answer_md


@pytest.mark.parametrize("question", ["headcount de JMP", "forecast de Sonae", "plantilla de Sonae", "pipeline de Portugal", "headcount de A&D"])
def test_a_no_source_topic_says_sin_fuente_not_which_name(real_tools, question):
    r = ask(make_engine(data_access(real_tools)), question)
    assert not _asked(r) and r.meta["outcome"] in ("honest_no", "refused"), (r.meta["outcome"], r.answer_md)


@pytest.mark.parametrize("question", ["Revenue de Transportation", "¿cómo va Transportation?", "Transportation"])
def test_cluster_against_mm_cluster_still_asks(real_tools, question):
    r = ask(make_engine(data_access(real_tools)), question)
    assert _asked(r) and "como Cluster" in r.answer_md.splitlines()[0] and "como MM-Cluster" in r.answer_md.splitlines()[0], r.answer_md


def test_the_declared_reading_of_a_real_name_offers_the_other_as_an_alternative(real_tools):
    from app.consulta import actions as ACT

    r = _answer(real_tools, "Revenue de Sonae")
    note = next((a for a in r.meta["assumptions"] if a.startswith("Leído como cliente SONAE GROUP")), None)
    assert note is not None, r.meta["assumptions"]
    alts = ACT.v3_alternatives([note], [{"kind": "measure", "label": "Revenue"}])
    assert alts == [{"label": "Ver el Sub-Ind Sonae", "question": "Revenue de Sub-Ind Sonae"}], alts


def test_readings_with_the_same_figures_say_so(real_tools):
    """«A&D» is the Sub-CG and the Sub-Ind with the same Revenue: the note stays minimal and offers nothing to click."""
    r = _answer(real_tools, "Revenue de A&D")
    assert "Leído como Sub-CG A&D; coincide con el Sub-Ind A&D." in r.answer_md, r.answer_md
