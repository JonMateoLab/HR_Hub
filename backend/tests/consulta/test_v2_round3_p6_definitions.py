"""Round 3, P6 (qset 2026-10-28): definitions beyond the first glossary (GILC, Contract CI, Total Backlog, Sub-CG vs
Sub-Ind, k$ vs k€, Book1, bps, B/(W) variants), «Defíneme» / «qué significa» / «qué incluye», and the B/(W) variants
side by side with the engine's figures. The questions are the real failing turns.

TRACE: REQ FR-11 (TDS §7); K-012, K-015, K-030, K-052, K-057; qset TRIAGE P6
"""

from __future__ import annotations

import pytest

from app.agents.consulta.v2.adapter import EngineDataAccess
from app.agents.consulta.v2.glossary import glossary_answer
from tests.consulta.v2_bank import ask


@pytest.mark.parametrize(
    "q,must",
    [
        ("Defíneme Missing Rev", ["k$", "no está reconocido"]),  # S229 (H5: «pendiente de facturar» mixed billing with recognition)
        ("¿Qué incluye el backlog total?", ["año en curso", "año siguiente", "años posteriores"]),  # S230
        ("¿Qué es un Sub-CG y en qué se diferencia de un Sub-Ind?", ["Sub-Ind", "Sub-CG", "cuelga"]),  # S233
        ("¿Por qué hay k$ y k€ en el cierre? ¿se pueden sumar?", ["k$", "k€", "nunca"]),  # S235
        ("¿qué son 203 puntos básicos de margen?", ["2,03 pp"]),  # S236
        ("¿Qué es Contract CI?", ["margen", "contract", "k$"]),  # S237
        ("¿Qué es Book1 y de dónde salen los datos?", ["extracto", "MMS", "MMB", "MME"]),  # S238
        ("¿Qué es el GILC%?", ["Restated", "Prior Year", "k€"]),
        ("¿Qué significa B/(W) Operations?", ["Operations", "Summary", "estándar"]),
        ("¿Qué es un MM-Cluster y por qué solo aparece en Mid Market?", ["Segment", "MM-PRD"]),  # S344
    ],
)
def test_definition_questions_answer_from_the_glossary_without_figures_of_the_close(q, must):
    got = glossary_answer(q)
    assert got is not None, q
    for m in must:
        assert m.casefold() in got.casefold(), (m, got)


def test_bps_is_a_hundredth_of_a_point_never_203_pp():
    got = glossary_answer("¿qué son 203 puntos básicos de margen?")
    assert "203 puntos básicos son 2,03 pp (no 203 pp)" in got


@pytest.mark.parametrize("q", ["¿Cuál es el GILC% de Revenue de Top Clients?", "¿Cuánto Revenue tiene Life Sciences?", "Contract CI de LS"])
def test_a_figure_question_is_not_a_definition(q):
    assert glossary_answer(q) is None


@pytest.fixture(scope="module")
def access(real_tools):
    return EngineDataAccess(real_tools)


@pytest.mark.data
@pytest.mark.parametrize(
    "q",
    ["¿Por qué difiere el B/(W) de Revenue entre Summary y el resto de hojas?", "Diferencia entre B/(W) Plan y B/(W) Plan Operations"],
)
def test_bw_variants_come_side_by_side_with_both_figures(access, tmp_path, q):
    res, _ = ask(q, access, tmp_path, {"intent": "sin_fuente", "topic": "otros periodos"})  # the baseline plan
    assert res.verified, res.meta["reasons"]
    for must in ("−5.372,28 k$", "−5.284,67 k$", "Operations", "Summary", "estándar"):
        assert must in res.answer_md, (must, res.answer_md)
