"""qset2 C20#2 (controller, 2026-11-04): a SUM over the rows the user was shown leads with what it is, then the figure; the
member names move to the footer. Presentation only: the figure, its unit and the plan are the engine's (VC-15 unchanged)."""

from __future__ import annotations

import pytest

from tests.consulta.v4.test_wpi_list_ops_e2e import follow, listed  # noqa: F401  (the fixture: a two-client listing)


@pytest.mark.parametrize("text", ["¿cuánto suman?", "¿suma?", "¿Cuánto suman los 2?"])
def test_a_sum_over_the_rows_shown_says_so_and_names_them_in_the_footer(listed, text):  # noqa: F811
    r = follow(listed, text)
    head, _, foot = r.answer_md.partition("\n")
    assert head == "Suma de Revenue vs plan (abs) de los 2 clientes mostrados: −200,00 k$.", r.answer_md
    assert "Sumo las" not in r.answer_md and "en todos los Sub-CG" not in r.answer_md, r.answer_md
    last = r.answer_md.strip().splitlines()[-1]
    assert last.startswith("*Clientes: CLIENT-A, CLIENT-B · ") and last.endswith("(mes)*"), last
    assert "CLIENT-A" not in head and "CLIENT-B" not in head


def test_the_other_list_operations_keep_their_wording(listed):  # noqa: F811
    r = follow(listed, "¿cuántos están en negativo?")
    assert "2 de 2" in r.answer_md and "Suma de" not in r.answer_md
