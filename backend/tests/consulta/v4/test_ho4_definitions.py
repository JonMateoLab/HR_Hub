"""Hold-out cause WHY / definitions (ISSUE-117): «¿qué es X?», «¿qué significa X?» and «diferencia entre X y Y» answer the glossary
definition of each term (no figures, no translator); «¿por qué?» with no metric to explain is never a bare value."""

from __future__ import annotations

import re

import pytest

from tests.consulta.v4.e2e_support import ask, data_access, make_engine


def _a(tools, q):
    eng = make_engine(data_access(tools))
    r = ask(eng, q)
    return eng, r


@pytest.mark.parametrize(
    "q",
    [
        "¿qué es Contract CI?",
        "¿qué significa Contract CI?",
        "dime qué es el Contract CI",
        "explícame Contract CI",
    ],
)
def test_what_is_x_is_its_definition_without_figures(tools, q):
    eng, r = _a(tools, q)
    assert r.meta["path"] == "recognizer" and not eng.translator.calls
    assert "Contract CI" in r.answer_md and not re.search(r"\d[\d.,]*\s*(?:k\$|k€|%)", r.answer_md)


@pytest.mark.parametrize(
    "q",
    [
        "¿cuál es la diferencia entre Sales y Revenue?",
        "diferencia entre Sales y Revenue",
        "¿en qué se diferencian Sales y Revenue?",
        "¿qué diferencia hay entre Sales y Revenue?",
        "¿Sales y Revenue son lo mismo?",
    ],
)
def test_the_difference_between_two_metrics_is_both_definitions(tools, q):
    eng, r = _a(tools, q)
    assert r.meta["path"] == "recognizer" and r.meta["outcome"] == "verified" and not eng.translator.calls, r.answer_md
    assert "Sales" in r.answer_md and "Revenue" in r.answer_md
    assert not re.search(r"\d[\d.,]*\s*(?:k\$|k€|%)", r.answer_md), r.answer_md  # no figures unless asked


@pytest.mark.parametrize(
    "q",
    [
        "diferencia entre Contract CI y CCI%",
        "¿qué diferencia hay entre Contract CI y el CCI%?",
        "¿Contract CI y CCI% son lo mismo?",
    ],
)
def test_the_difference_between_a_glossary_term_and_a_metric(tools, q):
    eng, r = _a(tools, q)
    assert r.meta["path"] == "recognizer" and not eng.translator.calls, r.answer_md
    assert "Contract CI" in r.answer_md and "CCI%" in r.answer_md
    assert not re.search(r"\d[\d.,]*\s*(?:k\$|k€)", r.answer_md)


@pytest.mark.parametrize("q", ["¿qué diferencia hay entre ALERTA y REVISAR?", "diferencia entre alerta y revisar"])
def test_alerta_and_revisar_are_defined_not_counted(tools, q):
    eng, r = _a(tools, q)
    assert r.meta["path"] == "recognizer" and not eng.translator.calls, r.answer_md
    assert "ALERTA" in r.answer_md and "REVISAR" in r.answer_md and "umbral" in r.answer_md
    assert not re.search(r"\b\d+\b", r.answer_md.split("*Perímetro")[0]), r.answer_md


def test_a_difference_that_names_a_client_is_not_a_definition(tools):
    from app.agents.consulta.v4.translate.backends import ReplayMiss

    with pytest.raises(ReplayMiss):  # not answered by the recognizer: it goes on to the translator (a data question)
        _a(tools, "diferencia entre Sales y Revenue de LS")
