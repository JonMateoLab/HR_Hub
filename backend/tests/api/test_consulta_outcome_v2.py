"""Closed reason mapping of the unverified view (legacy v1/v2 turns): «clarify» vs «unverified» + a closed, figure-free reason (UX review S1).
SYNTHETIC: the answers and figures below are invented; no real data.
TRACE: REQ FR-11, FR-14; UX review §3.2"""

from __future__ import annotations

import re

import pytest

from app.consulta.unverified import HEADLINE, REASON_TEXTS, reason_code, unverified_view

SECRET = "987.654,32 k$"  # a figure of the REJECTED answer: it must never reach the client


@pytest.mark.parametrize(
    ("reason", "code"),
    [
        ("el seguimiento cambia de métrica (Revenue) sin que la pregunta la nombre", "followup_lost"),
        (
            "cifra implausible para su unidad en un componente (base diminuta o error del motor): 9 %",
            "figure_check",
        ),
        (
            "«este mes» es el cierre cargado (Sep FY27): respondido como «otro periodo» (sin dato)",
            "period_mismatch",
        ),
        ("la respuesta no nombra 3 de 9 grupos: A, B", "table_incomplete"),
        ("la pregunta pide revenue y el plan no lo incluye (Sales GILC%)", "metric_mismatch"),
        ("la pregunta nombra Portugal y el plan no filtra ni agrupa por país", "perimeter_mismatch"),
        ("x", "other"),
        ("algo que nadie previó", "other"),
    ],
)
def test_reason_mapping_is_closed(reason, code):
    assert reason_code([reason]) == code
    v = unverified_view([reason])
    assert v["reason_text"] == REASON_TEXTS[code] and reason not in v["reason_text"]


def test_unknown_or_missing_reasons_are_generic():
    assert reason_code(None) == reason_code([]) == reason_code([None, 3]) == "other"  # type: ignore[list-item]
    assert HEADLINE not in REASON_TEXTS.values()
    assert all(not re.search(r"\d", t) for t in REASON_TEXTS.values())
