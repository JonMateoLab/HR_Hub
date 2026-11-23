"""Hold-out FUZZY (ISSUE-093): a fuzzy match never turns an ordinary lower-case word into an entity (an ordinary word that
only resembles a name of the close, like «portal» next to a Sub-CG called PORTUGAL). Below a strict similarity, and with no
proper-noun shape or cue noun, the engine asks («¿Te refieres a …?») instead of answering the wrong entity as verified.
A typo of a written name (capitalised, or after «cliente»), and a spelling almost identical to a label, are still read,
and still say so. The synthetic close has the Sub-CG PORTUGAL (config) and the clients CLIENT-A / CLIENT-B."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.translate.backends import ReplayMiss
from tests.consulta.v4.e2e_support import ask, data_access, make_engine

OK = ("verified", "verified_with_assumption")


def _table(eng, q):
    from app.agents.consulta.v4.ingress.normalize import normalize
    from app.agents.consulta.v4.resolve.mentions import resolve

    lex = eng.lexicon()
    return resolve(normalize(q, lex), lex)


@pytest.mark.parametrize(
    "q",
    ["revenue en portal", "¿cuánto es el revenue del portal?", "dame el sales de portal por favor"],
)
def test_an_ordinary_word_close_to_a_name_is_asked_never_applied(tools, q):
    eng = make_engine(data_access(tools))
    t = _table(eng, q)
    assert not [m for m in t.mentions if any(r.match == "near" for r in m.candidates)], [m.text for m in t.mentions]
    assert [u.hint for u in t.doubtful] == ["confirm"] and not t.unknown, t.doubtful
    r = ask(eng, q)
    assert r.meta["outcome"] == "clarify" and not eng.translator.calls, (r.meta["outcome"], r.answer_md)
    assert "¿Te refieres a" in r.answer_md and "PORTUGAL" in r.answer_md and "portal" in r.answer_md, r.answer_md
    assert "Perímetro" not in r.answer_md and "0 (" not in r.answer_md, r.answer_md  # no figure of the other entity


@pytest.mark.parametrize("q", ["¿qué alertas hay en el portal?", "dame las alertas del portal", "resumen del portal"])
def test_a_question_a_recognizer_answers_ignores_the_word_and_is_for_the_close_it_says(tools, q):
    """«alertas en el portal»: the portal is the app. The recognizer answers for the whole close, which the footer says;
    the word is never PORTUGAL."""
    eng = make_engine(data_access(tools))
    r = ask(eng, q)
    assert "PORTUGAL" not in r.answer_md and "todo el cierre" in r.answer_md, r.answer_md


def test_the_option_answers_the_entity_the_user_confirmed(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "revenue en portal")
    oid = r.meta["clarify_options"][0]["id"]
    w = ask(eng, "sí", state=r.meta["state_json"], choice=oid)
    assert "PORTUGAL" in w.answer_md and "No encuentro" not in w.answer_md and not eng.translator.calls, w.answer_md


def test_the_answer_to_the_question_reads_the_word_as_a_plain_word(tools):
    """«no, el portal de la aplicación»: the pending question is open, so the word is NOT asked about again."""
    eng = make_engine(data_access(tools))
    r = ask(eng, "revenue en portal")
    q2 = "no, me refiero al revenue de la aplicación portal"
    with pytest.raises(ReplayMiss):  # it went on to the translator: the word was NOT asked about a second time
        ask(eng, q2, state=r.meta["state_json"])
    assert eng.translator.calls


@pytest.mark.parametrize("q", ["revenue de clientb", "Revenue de topclient", "dame el revenue del cliente clienb"])
def test_a_close_spelling_or_a_written_name_is_still_read_as_the_name(tools, q):
    eng = make_engine(data_access(tools))
    t = _table(eng, q)
    assert t.doubtful == (), t.doubtful
    assert any(r.match == "near" for m in t.mentions for r in m.candidates), [m.text for m in t.mentions]
