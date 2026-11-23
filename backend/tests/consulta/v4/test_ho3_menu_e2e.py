"""Hold-out MENU (promotion v4p): a question that says what it wants got the generic «¿Qué quieres ver?» menu. Three roots:
(1) CL-2 («nothing the question could be about») fired on words the lexicon does not map («hace un año», «esta semana»,
«cola larga»): a question with content of its own that nobody read goes to the translator, never to the menu;
(2) «mi bloque» asked «¿De qué bloque?» although the question named the block; (3) «qué hoja no llega» (singular) was not a
reconciliation cue. The menu stays for a question that really carries no metric and no perimeter."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.translate.backends import ReplayMiss
from tests.consulta.v4.e2e_support import ask, data_access, make_engine

OK = ("verified", "verified_with_assumption")
MENU = ("¿Qué quieres ver?", "Resumen del cierre")

# own content the lexicon does not read -> the translator decides (no menu); invented phrasings, several per root
UNREAD_CONTENT = [
    "¿Estamos por encima o por debajo de lo que facturamos hace un año?",
    "¿vamos mejor que hace doce meses?",
    "¿Qué debería revisar esta semana y con quién?",
    "dónde se me escapa lo de la cola larga",
    "la mayor en k$",
    "¿cuánto plan tiene?",
]
VAGUE = ["hola", "¿qué me cuentas?", "¿qué tal?", "buenas, ¿qué hay?", "a ver", "dime algo"]


@pytest.mark.parametrize("text", UNREAD_CONTENT)
def test_a_question_with_content_nobody_read_reaches_the_translator_not_the_menu(tools, text):
    eng = make_engine(data_access(tools))
    with pytest.raises(ReplayMiss):  # the translator was asked: it owns the reading
        ask(eng, text)
    assert len(eng.translator.calls) == 1


@pytest.mark.parametrize("text", VAGUE)
def test_a_question_with_no_metric_and_no_perimeter_still_gets_the_menu(tools, text):
    eng = make_engine(data_access(tools))
    r = ask(eng, text)
    assert r.meta["outcome"] == "clarify" and not eng.translator.calls, (r.meta["outcome"], r.answer_md)


@pytest.mark.parametrize("text", ["NS: cómo va mi bloque, revenue y sales vs plan?", "mi bloque es MO, tengo missing rev?"])
def test_the_block_named_in_the_question_is_not_asked_again(tools, text):
    eng = make_engine(data_access(tools))
    try:
        r = ask(eng, text)
    except ReplayMiss:
        return  # to the translator with the block mention: fine
    assert "¿De qué bloque?" not in r.answer_md, r.answer_md


@pytest.mark.parametrize("text", ["qué hoja no llega?", "¿qué hojas no llegan al 100?", "que hoja no cuadra"])
def test_which_sheet_does_not_reach_is_a_reconciliation_question(tools, text):
    eng = make_engine(data_access(tools))
    r = ask(eng, text)
    assert not any(m in r.answer_md for m in MENU) and not eng.translator.calls, r.answer_md


MEMBERS = ("NS", "JMP", "MO", "AG")


@pytest.mark.parametrize(
    ("text", "block", "left"),
    [
        ("NS: cómo va mi bloque, revenue y sales vs plan?", "NS", "NS: cómo va, revenue y sales vs plan?"),
        ("mi bloque es MO, tengo missing rev?", "MO", "MO, tengo missing rev?"),
        ("en mi bloque, que es AG, cuánto revenue", "AG", "en, que es AG, cuánto revenue"),
        ("compara mi bloque con JMP", None, None),
        ("¿cómo va mi bloque frente a NS?", None, None),
        ("cómo va mi bloque", None, None),
    ],
)
def test_the_block_the_user_declares_as_theirs_vs_the_other_side_of_a_comparison(text, block, left):
    from app.agents.consulta.v4.ingress.mine import declared_block, drop_possessive

    assert declared_block(text, MEMBERS) == block
    if left:
        assert drop_possessive(text) == left
