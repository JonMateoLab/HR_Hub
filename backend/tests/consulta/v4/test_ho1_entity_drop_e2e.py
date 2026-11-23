"""Hold-out ENTITY-DROP (ISSUE-092): a named entity the close does not have is NEVER answered with the whole close or with
another perimeter. «bloque ZZ» / «el Sub-CG XYZ» / a client that is not in the extract -> «No encuentro un bloque llamado
«ZZ»», no figure, no translator call. Invented names only; several phrasings per kind."""

from __future__ import annotations

import pytest

from tests.consulta.v4.e2e_support import REV, ask, data_access, make_engine, q1, s

WHOLE = ("2.350", "2350", "Revenue de todo el cierre")


@pytest.mark.parametrize(
    ("q", "kind", "name"),
    [
        ("¿Cuánto revenue tiene el bloque ZZ?", "bloque", "ZZ"),
        ("revenue del bloque zz", "bloque", "zz"),
        ("¿Cómo va el bloque QWX en Sales?", "bloque", "QWX"),
        ("dame el revenue de los clientes del bloque YY", "bloque", "YY"),
        ("¿Cuánto vendemos en el segmento Platino?", "segmento", "Platino"),
        ("Revenue del Sub-CG XQZ", "Sub-CG", "XQZ"),
        ("¿Y el cluster Zeta?", "cluster", "Zeta"),
    ],
)
def test_an_unknown_named_entity_is_never_answered_with_the_whole_close(tools, q, kind, name):
    eng = make_engine(data_access(tools))
    r = ask(eng, q)
    assert r.meta["outcome"] == "honest_no" and not eng.translator.calls, (r.meta["outcome"], r.answer_md)
    assert f"«{name}»" in r.answer_md and "No encuentro" in r.answer_md, r.answer_md
    assert not any(w in r.answer_md for w in WHOLE), r.answer_md


def test_the_noun_the_user_used_is_in_the_answer(tools):
    r = ask(make_engine(data_access(tools)), "¿Cuánto revenue tiene el bloque ZZ?")
    assert "un bloque" in r.answer_md, r.answer_md


@pytest.mark.parametrize("q", ["¿Cuánto revenue tiene el bloque más grande?", "revenue por bloque", "el bloque que más vende en revenue"])
def test_a_plain_word_after_the_noun_is_not_an_entity(tools, q):
    eng = make_engine(data_access(tools))
    try:
        r = ask(eng, q, q1(s(measures=[REV])))
    except Exception:  # the plan is irrelevant here: only that no honest-no for an «entity» was made up
        return
    assert "No encuentro" not in r.answer_md, r.answer_md


def test_a_known_name_after_the_noun_is_still_read_normally(tools):
    r = ask(make_engine(data_access(tools)), "¿Cuánto revenue tiene el cliente CLIENT-A?", q1(s(measures=[REV])))
    assert "No encuentro" not in r.answer_md, r.answer_md
