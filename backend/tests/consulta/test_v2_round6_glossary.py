"""Round 6, P14 (qset2 S171): a question about the RELATION between two vocabulary terms is a glossary question; the
match ignores hyphens / spaces / accents.

TRACE: REQ FR-11 (TDS §7); K-059; qset2 TRIAGE P14
"""

from __future__ import annotations

import pytest

from app.agents.consulta.v2.glossary import glossary_answer


@pytest.mark.parametrize(
    "q,needle",
    [
        ("cluster y mm-cluster son lo mismo?", "MM-Cluster"),
        ("¿Cluster y MM Cluster es lo mismo?", "MM-Cluster"),
        ("sub-cg y sub-ind, en que se diferencian", "Sub-Ind"),
        ("¿En qué se diferencia un Sub-Ind de un Sub-CG?", "Sub-Ind"),
        ("qué es el mm_cluster", "MM-Cluster"),
    ],
)
def test_relation_between_terms_is_a_glossary_answer(q, needle):
    assert needle in (glossary_answer(q) or "")


@pytest.mark.parametrize("q", ["revenue de airbus es lo mismo que sales?", "airbus vs amadeus", "¿cuánto es el Revenue?"])
def test_data_questions_are_not_glossary(q):
    assert glossary_answer(q) is None


@pytest.mark.parametrize(
    "q",
    [
        "Explícame el gap de Sales contra plan, de dónde viene",  # bank CG-09: causes, not provenance
        "¿De dónde viene la caída de Revenue de LS?",
        "de donde vienen las desviaciones de margen",
    ],
)
def test_where_does_a_gap_come_from_is_not_the_book1_definition(q):
    assert glossary_answer(q) is None


@pytest.mark.parametrize(
    "q",
    ["¿De dónde sale esta cifra?", "¿y de dónde sale?", "de donde salen los datos", "¿De dónde sacas estos números?"],
)
def test_where_does_this_figure_come_from_is_book1(q):
    a = glossary_answer(q)
    assert a and "Book1" in a
