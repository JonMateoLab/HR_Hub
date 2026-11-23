"""Bank CT-24 (v4j-nightly, flip since v4i by 9acf9c1): «¿Por qué Book to Bill de Book1 no vale como B2B?» is a relation between two terms of the vocabulary.
«Book to Bill» had no glossary entry, so the translator's definition (with the B2B measure, which QV-21 now refuses) failed twice and the answer was the
fallback. The column has its entry (K-054) and «no vale como» is a relation cue: both terms get their own definition, with no translator. SYNTHETIC close."""

from __future__ import annotations

import pytest

from tests.consulta.v4.e2e_support import ask, data_access, make_engine


@pytest.mark.parametrize(
    "q",
    [
        "¿Por qué Book to Bill de Book1 no vale como B2B?",
        "¿Por qué el Book to Bill no sirve como B2B?",
        "¿Book to Bill y B2B son lo mismo?",
        "¿Por qué el book-to-bill no equivale al B2B?",
    ],
)
def test_book_to_bill_against_b2b_is_answered_from_both_definitions(tools, q):
    eng = make_engine(data_access(tools))
    r = ask(eng, q)
    assert not eng.translator.calls, r.answer_md
    assert r.meta["outcome"] in ("verified", "verified_with_assumption"), r.answer_md
    low = r.answer_md.lower()
    assert "book to bill" in low and "sales / revenue" in low, r.answer_md


def test_a_definition_question_about_the_column_alone(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "¿Qué es el Book to Bill?")
    assert "no es el b2b" in r.answer_md.lower(), r.answer_md
