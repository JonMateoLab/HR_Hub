"""Post-answer verification: numbers present/absent (es-ES / en normalisation), unknown component ids, tables.

TRACE: REQ FR-11, FR-13 (TDS §7); NFR-07; ADR-0006, ADR-0007; TC: verification logic
"""

from __future__ import annotations

import pytest

from app.agents.consulta import verify as V

CALLS = [
    {
        "tool": "get_kpis",
        "args": {"filters": {"Service Group": "CON"}, "n": 3},
        "result": {
            "kpis": {
                "Revenue": {"value": 68491.32, "unit": "k$", "display": "68.491,32 k$"},
                "Revenue B/(W) Plan": {"value": -5372.28, "unit": "k$", "display": "−5.372,28 k$"},
                "CCI%": {"value": 2.34, "unit": "%", "display": "2,34 %"},
            }
        },
    }
]
REG = {"ch_1": {"id": "ch_1", "type": "chart"}, "tb_1": {"id": "tb_1", "type": "table"}}


def ok(md: str, q: str = "") -> V.Verification:
    return V.verify(md, CALLS, REG, q)


@pytest.mark.parametrize(
    "md",
    [
        "Revenue: **68.491,32 k$**.",  # es-ES exact
        "Revenue: 68,491.32 k$.",  # en exact
        "Revenue ronda los 68.491 k$.",  # es thousands, rounded to integer
        "Desviación de −5.372,28 k$ vs plan.",  # unicode minus
        "Está 5.372,28 k$ por debajo del plan.",  # sign-insensitive
        "CCI% de 2,34 %, es decir 2,3 % redondeado.",
        "Top 3 en el filtro.",  # 3 comes from tool args
        "Cierre de 2026 (FY27) con Q1.",  # years and identifiers are not figures
        "1. Primero\n2. Segundo: 68.491,32 k$",  # list markers are not figures
        "Ver [vista](/explore/sub-cg?path=Top%20Client%202345).",  # link targets are not figures
        "No lo sé. Sin fuente.",
    ],
)
def test_numbers_present_are_verified(md):
    v = ok(md)
    assert v.ok, v.reasons


@pytest.mark.parametrize(
    "md",
    ["Revenue: 70.000,00 k$.", "Margen del 31,5 %.", "Son 12 clientes.", "Un total de 1.234.567,89 k$."],
)
def test_numbers_absent_fail(md):
    v = ok(md)
    assert not v.ok and v.unverified_numbers, md


def test_question_numbers_are_allowed_but_not_arbitrary_ones():
    assert ok("Los 7 mayores.", q="dame los 7 mayores").ok
    assert not ok("Los 7 mayores.").ok


def test_llm_arithmetic_is_caught():
    # 68.491,32 - 5.372,28 = 63.119,04: a figure the LLM computed itself, not returned by any tool
    assert not ok("Plan: 63.119,04 k$").ok


def test_unknown_component_id_fails_and_known_passes():
    assert not ok('Mira:\n```ui\n{"id": "ch_zzz"}\n```').ok
    assert ok('Mira:\n```ui\n{"id": "ch_1"}\n```').component_ids == ["ch_1"]
    assert ok('```chart\n{"id": "ch_1"}\n```').ok  # back-compat fence
    assert not ok("```ui\nnot json\n```").ok


def test_component_ids_are_deduplicated_in_order():
    v = ok('```ui\n{"id": "tb_1"}\n```\ny\n```ui\n{"id": "ch_1"}\n```\n```ui\n{"id": "tb_1"}\n```')
    assert v.ok and v.component_ids == ["tb_1", "ch_1"]


def test_markdown_table_with_digits_fails():
    md = "| Cliente | Revenue |\n|---|---|\n| A | 68.491,32 k$ |\n"
    v = ok(md)
    assert not v.ok and any("tabla" in r for r in v.reasons)
    assert ok("| Concepto | Significado |\n|---|---|\n| CCI% | margen sobre revenue |\n").ok


def test_numbers_inside_code_fences_are_not_prose():
    assert ok('```ui\n{"id": "ch_1"}\n```').ok


@pytest.mark.parametrize(
    ("tok", "expect"),
    [
        ("5.372,28", [(5372.28, 2)]),
        ("5,372.28", [(5372.28, 2)]),
        ("68.491", [(68.491, 3), (68491.0, 0)]),
        ("2,5", [(2.5, 1)]),
    ],
)
def test_candidates(tok, expect):
    got = V.candidates(tok)
    for e in expect:
        assert e in got
