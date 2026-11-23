"""D-AMBIG 2 (controller 2026-11-05, ISSUE-154): a name in several dimensions is ANSWERED with the usual reading and DECLARED, the other
readings one click away (`alternatives`). Precedence (config `clarify.dimension_precedence`): Sub-CG > client > Responsable block >
Cluster > Sub-Ind > Portfolio > country. It ASKS only when no reading is clearly the usual one (Cluster vs MM-Cluster, ISSUE-096).
Context that fixes the dimension still wins. SYNTHETIC names (tests/consulta/v4/ambig2_support.py)."""

from __future__ import annotations

import re

import pytest

from app.agents.consulta.v4.ingress.normalize import normalize
from app.agents.consulta.v4.resolve.mentions import resolve
from app.agents.consulta.v4.translate.backends import ReplayMiss
from app.consulta import actions as ACT
from tests.consulta.v4.ambig2_support import amb2_tools  # noqa: F401  (fixture)
from tests.consulta.v4.e2e_support import REV, ask, data_access, make_engine, mention, q1, s

OK = ("verified", "verified_with_assumption")
PHRASINGS = ["Revenue de {n}", "¿cómo va {n}?", "dame el revenue de {n}", "¿cuánto es el revenue de {n}?", "{n} revenue"]
# name -> (usual dimension word, the other dimension word, the value of the other reading)
USUAL = {"Zenith": ("Sub-CG", "cliente"), "Omega": ("cliente", "Sub-Ind"), "Kappa": ("Sub-CG", "Sub-Ind"), "Theta": ("Cluster", "Sub-Ind")}


def _asked(r) -> bool:
    return r.meta.get("outcome") == "clarify" and bool(re.search(r"¿«[^»]+» como ", r.answer_md))


def _answer(eng, question, state=None):
    """The turn as the translator would answer it: a `valor` of Revenue over the name's mention, bound WITHOUT a reading."""
    lex = eng.lexicon()
    table = resolve(normalize(question, lex), lex)
    name = next(m for m in table.mentions if m.type in ("dim_value", "client", "block") and not m.weak)
    return ask(eng, question, q1(s(measures=[REV], perimeter=mention(name.id))), state=state)


@pytest.mark.parametrize("name", list(USUAL))
@pytest.mark.parametrize("phrasing", PHRASINGS)
def test_a_name_in_two_dimensions_is_answered_with_the_usual_reading_and_declared(amb2_tools, name, phrasing):  # noqa: F811
    r = _answer(make_engine(data_access(amb2_tools)), phrasing.format(n=name))
    assert not _asked(r) and r.meta["outcome"] in OK, (r.meta["outcome"], r.answer_md)
    usual, other = USUAL[name]
    assert re.search(rf"Leído como {re.escape(usual)} [^;]+; también existe el {re.escape(other)} [^.]+\.", r.answer_md), r.answer_md


def test_the_exact_note_text(amb2_tools):  # noqa: F811
    r = _answer(make_engine(data_access(amb2_tools)), "Revenue de Kappa")
    assert "Leído como Sub-CG Kappa; también existe el Sub-Ind Kappa." in r.answer_md, r.answer_md


def test_the_declared_note_is_the_only_reading_note(amb2_tools):  # noqa: F811
    r = _answer(make_engine(data_access(amb2_tools)), "Revenue de Kappa")
    assert "Leo «Kappa» como" not in r.answer_md, r.answer_md


@pytest.mark.parametrize("name", list(USUAL))
def test_the_other_reading_is_a_one_click_alternative(amb2_tools, name):  # noqa: F811
    r = _answer(make_engine(data_access(amb2_tools)), f"Revenue de {name}")
    note = next(a for a in r.meta["assumptions"] if a.startswith("Leído como"))
    alts = ACT.v3_alternatives([note], [{"kind": "measure", "label": "Revenue"}])
    other = USUAL[name][1]
    assert len(alts) == 1 and alts[0]["label"].startswith("Ver ") and other in alts[0]["label"], alts
    assert alts[0]["question"].startswith("Revenue de ") and other in alts[0]["question"], alts
    assert not re.search(r"\d", alts[0]["label"] + alts[0]["question"]), alts  # labels, never figures


def test_every_alternative_question_is_answered_not_asked(amb2_tools):  # noqa: F811
    eng = make_engine(data_access(amb2_tools))
    r = _answer(eng, "Revenue de Zenith")
    note = next(a for a in r.meta["assumptions"] if a.startswith("Leído como"))
    (alt,) = ACT.v3_alternatives([note], [{"kind": "measure", "label": "Revenue"}])
    try:
        r2 = ask(eng, alt["question"])
    except ReplayMiss:
        return  # the translator was reached: the dimension was fixed by the words of the question
    assert not _asked(r2), r2.answer_md


def test_precedence_lives_in_the_config():
    from app.agents.consulta.v4.policy import policies as POL

    c = POL.clarify()
    assert c["dimension_precedence"][:3] == ["Sub-CG", "Master Client Level 1 Name", "responsable_block"]
    assert c["ask_between"] == [["Cluster", "MM-Cluster"]]


def test_precedence_follows_the_config_order():
    from app.agents.consulta.v4.resolve.dimensions import usual_reading

    class R:  # noqa: D106
        def __init__(self, i):
            self.id = i

    comp = (("Sub-Ind", R("a")), ("Sub-CG", R("b")), ("Master Client Level 1 Name", R("c")))
    assert usual_reading(comp, ["Sub-CG", "Master Client Level 1 Name", "Sub-Ind"], [])[0] == "Sub-CG"
    assert usual_reading(comp, ["Sub-Ind", "Sub-CG"], [])[0] == "Sub-Ind"
    assert usual_reading(comp, ["Master Client Level 1 Name"], [])[0] == "Master Client Level 1 Name"
    assert usual_reading(comp, [], []) is None  # no reading is ranked: nothing is clearly the usual one


# ---------------------------------------------------------------- still asks: no reading is clearly the usual one
@pytest.mark.parametrize("phrasing", PHRASINGS)
def test_cluster_versus_mm_cluster_still_asks(amb2_tools, phrasing):  # noqa: F811
    eng = make_engine(data_access(amb2_tools))
    r = ask(eng, phrasing.format(n="Gamma"))
    assert _asked(r) and not r.verified and not eng.translator.calls, (r.meta.get("outcome"), r.answer_md)
    q = r.answer_md.splitlines()[0]
    assert "como Cluster" in q and "como MM-Cluster" in q, q


# ---------------------------------------------------------------- context that fixes the dimension still wins over precedence
@pytest.mark.parametrize(
    ("question", "word"),
    [("Revenue del cliente Zenith", "cliente"), ("Revenue del Sub-CG Zenith", "Sub-CG"), ("Revenue del sub-ind Kappa", "Sub-Ind")],
)
def test_a_dimension_word_beside_the_name_wins_over_precedence(amb2_tools, question, word):  # noqa: F811
    eng = make_engine(data_access(amb2_tools))
    try:
        r = ask(eng, question)
    except ReplayMiss:
        return
    assert not _asked(r) and "también existe" not in r.answer_md, r.answer_md


def test_the_focus_dimension_wins_over_precedence(amb2_tools):  # noqa: F811
    eng = make_engine(data_access(amb2_tools))
    r1 = ask(eng, "Revenue por cliente", q1(s("ranking", measures=[REV], group_by=[{"kind": "dim", "name": "Master Client Level 1 Name"}], limit=5)))
    assert r1.meta["outcome"] in OK, r1.answer_md
    try:
        r2 = ask(eng, "¿y Zenith?", state=r1.meta["state_json"])
    except ReplayMiss:
        return
    assert "Leído como Sub-CG" not in r2.answer_md, r2.answer_md


def test_a_name_in_one_dimension_declares_nothing(amb2_tools):  # noqa: F811
    r = _answer(make_engine(data_access(amb2_tools)), "Revenue de Beta")
    assert "Leído como" not in r.answer_md and "también existe" not in r.answer_md, r.answer_md


# ---------------------------------------------------------------- the clarifier (ISSUE-157) against the precedence
def test_without_the_parenthesis_the_name_is_answered_with_the_usual_reading_and_declared(amb2_tools):  # noqa: F811
    r = _answer(make_engine(data_access(amb2_tools)), "Revenue de RTL")
    assert not _asked(r) and "Leído como Sub-CG RTL; también existe el Sub-Ind RTL." in r.answer_md, r.answer_md


def test_a_parenthesis_that_names_no_reading_fixes_nothing(amb2_tools):  # noqa: F811
    """«(a ver)» is not a reading of the name: the usual reading still answers and is declared."""
    r = _answer(make_engine(data_access(amb2_tools)), "Revenue de Kappa (a ver)")
    assert not _asked(r) and "Leído como Sub-CG Kappa" in r.answer_md, r.answer_md


def test_the_block_noun_with_its_complement_is_a_dimension_word():
    from app.agents.consulta.v4.resolve.dimensions import _BLOCK_NOUN

    for before in ("revenue de bloque ", "revenue del bloque de ", "revenue de bloque de responsable ", "revenue del bloque de responsable "):
        assert _BLOCK_NOUN.search(before), before
    assert not _BLOCK_NOUN.search("revenue de ")


@pytest.mark.parametrize(
    ("notes", "labels", "questions"),
    [
        (["Leído como Sub-CG A&D; también existe el Sub-Ind A&D."], ["Ver el Sub-Ind A&D"], ["Revenue de Sub-Ind A&D"]),
        (
            ["Leído como Sub-CG X; también existen el cliente Y, el Cluster Z y el país W."],
            ["Ver el cliente Y", "Ver el Cluster Z", "Ver el país W"],
            ["Revenue de cliente Y", "Revenue de Cluster Z", "Revenue de país W"],
        ),
    ],
)
def test_alternatives_come_from_the_declared_note(notes, labels, questions):
    got = ACT.v3_alternatives(notes, [{"kind": "measure", "label": "Revenue"}])
    assert [a["label"] for a in got] == labels and [a["question"] for a in got] == questions, got


def test_a_note_that_only_says_the_figures_coincide_has_no_alternative():
    assert ACT.v3_alternatives(["Leído como Sub-CG Sigma; coincide con el cliente Sigma."], []) == []
