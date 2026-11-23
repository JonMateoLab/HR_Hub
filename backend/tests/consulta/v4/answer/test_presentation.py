"""ADR-0043: the deterministic recogniser of the chart shape a question asks for (first question and follow-up)."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.answer.presentation import coerce, format_only, read_presentation


@pytest.mark.parametrize(
    ("text", "shape"),
    [
        ("¿De dónde viene el gap de Revenue? En barras por Sub-CG", "bar"),
        ("¿Cómo se reparte el Revenue por bloque? En tarta", "pie"),
        ("Revenue por bloque en un gráfico de tarta", "pie"),
        ("Revenue por bloque en un grafico de quesitos", "pie"),
        ("Sales por Sub-CG como gráfico de barras", "bar"),
        ("Dame una tabla con el B2B por Sub-CG", "table"),
        ("Revenue por mes en línea", "line"),
        ("revenue por mes en linea", "line"),
        ("En tabla, no, mejor en tarta", "pie"),  # the last one named wins
    ],
)
def test_a_first_question_names_its_shape(text, shape):
    assert read_presentation(text) == shape
    assert format_only(text) is None  # it also asks for data: the plan is read as usual


@pytest.mark.parametrize(
    ("text", "shape"),
    [
        ("Ahora en tarta", "pie"),
        ("ahora en tarta?", "pie"),
        ("Ponlo en tabla", "table"),
        ("¿Y en barras?", "bar"),
        ("y en barras", "bar"),
        ("Pásalo a línea", "line"),
        ("pasalo a linea", "line"),
        ("Mejor en tabla", "table"),
        ("En un gráfico de tarta, por favor", "pie"),
        ("En gráfico de barras.", "bar"),
        ("Pásalo a gráfico", "chart"),
    ],
)
def test_a_follow_up_that_only_changes_the_shape(text, shape):
    assert format_only(text) == shape


@pytest.mark.parametrize(
    "text",
    [
        "¿Va Revenue en línea con el plan?",
        "Revenue en linea con el plan",
        "Resúmelo en una frase",
        "Revenue de LS",
    ],
)
def test_no_shape_is_read_where_none_is_asked(text):
    assert read_presentation(text) is None and format_only(text) is None


def test_a_stored_preference_is_coerced():
    assert (
        coerce("pie") == "pie"
        and coerce("chart") == "auto"
        and coerce(None) == "auto"
        and coerce("donut") == "auto"
    )
