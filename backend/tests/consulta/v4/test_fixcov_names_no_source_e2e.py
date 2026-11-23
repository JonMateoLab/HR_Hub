"""«¿Quién lleva esa Sub-CG, nombre y apellido?»: the close holds the leaders' CODES, never their names. With an anaphoric
Sub-CG («esa») the owners recogniser read the pronoun and the axis word as unexplained mentions and handed the question
to the translator, which emitted a `meta` step the engine answers as «aún no está disponible» (cset K64#1: UNVERIFIED).
«personas hay en su equipo» is the talent «sin fuente» topic (K64#2)."""

from __future__ import annotations

from tests.consulta.v4.e2e_support import REV, ask, data_access, make_engine, mention, q1, s


def _ls(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "Revenue de LS", q1(s(measures=[REV], perimeter=mention("m2"))))
    return eng, r


def test_the_name_of_the_leader_of_that_sub_cg_is_the_owners_answer_not_the_translator(tools):
    eng, r = _ls(tools)
    n = len(eng.translator.calls)
    r = ask(eng, "¿Quién lleva esa Sub-CG, nombre y apellido?", state=r.meta["state_json"])
    assert len(eng.translator.calls) == n and r.meta["path"] == "recognizer", r.answer_md
    assert "no están" in r.answer_md.lower() or "nombre" in r.answer_md.lower(), r.answer_md


def test_how_many_people_are_in_a_team_is_the_talent_no_source(tools):
    eng, r = _ls(tools)
    r = ask(eng, "¿Y cuántas personas hay en su equipo?", state=r.meta["state_json"])
    assert r.meta["path"] == "recognizer" and r.meta["outcome"] == "honest_no", r.answer_md
    assert "talento" in r.answer_md
