"""Hold-out FUZZY on the REAL close (ISSUE-093): ordinary words that resemble a client or a Sub-CG are asked about, never
applied; written names and close spellings still resolve."""

from __future__ import annotations

import pytest

from tests.consulta.v4.e2e_support import ask, data_access, make_engine

pytestmark = pytest.mark.data


def _t(eng, q):
    from app.agents.consulta.v4.ingress.normalize import normalize
    from app.agents.consulta.v4.resolve.mentions import resolve

    lex = eng.lexicon()
    return resolve(normalize(q, lex), lex)


@pytest.mark.parametrize("q", ["¿qué alertas hay en el portal?", "dame las alertas del portal"])
def test_a_recognised_question_ignores_the_word_and_never_answers_the_other_entity(real_tools, q):
    eng = make_engine(data_access(real_tools))
    r = ask(eng, q)
    assert "PORTUGAL" not in r.answer_md and "todo el cierre" in r.answer_md, r.answer_md


@pytest.mark.parametrize("q", ["revenue en portal", "dame el revenue de la accion", "¿cuánto vende accion?"])
def test_ordinary_words_close_to_a_real_name_are_asked(real_tools, q):
    eng = make_engine(data_access(real_tools))
    t = _t(eng, q)
    assert not [m for m in t.mentions if any(r.match == "near" for r in m.candidates)], [(m.text, m.type) for m in t.mentions]
    r = ask(eng, q)
    assert r.meta["outcome"] == "clarify" and "¿Te refieres a" in r.answer_md, (r.meta["outcome"], r.answer_md)


@pytest.mark.parametrize("q", ["Revenue de Ferovial", "revenue del cliente ferovial", "Revenue de Gifols"])
def test_a_written_name_with_a_typo_is_still_read(real_tools, q):
    eng = make_engine(data_access(real_tools))
    t = _t(eng, q)
    assert any(r.match == "near" for m in t.mentions for r in m.candidates) and not t.doubtful
