"""Hold-out SHARE (ISSUE-094): the verifier never lets a composition with no axis through (one row, 100 % of itself)."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.verify.checks import vc05
from tests.consulta.v4.verify._fakes import FOOTER, Env, Row, StepRes, codes, query, rev_fact, step


@pytest.mark.parametrize("label", ["CLIENT-A", "Top Client", "NS"])
def test_a_composition_without_an_axis_is_rejected(label):
    sr = StepRes(output="composicion", facts=(rev_fact(),), rows=(Row(label, {"Revenue": 1.0}),), rows_total=1, order_key=None)
    md = f"Revenue **68.491,32 k$**: {label} (100,00 %)\n\n" + FOOTER
    assert "composition_without_axis" in codes(vc05(Env(plan=query(step(output="composicion")), steps=(sr,), answer_md=md).input()))


def test_a_composition_with_an_axis_is_not():
    g = [{"kind": "dim", "name": "Sub-CG"}]
    rows = tuple(Row(f"G{i}", {"Revenue": 1.0}) for i in range(2))
    sr = StepRes(output="composicion", facts=(rev_fact(),), rows=rows, rows_total=2, order_key=None)
    md = "Revenue **68.491,32 k$**: G0, G1\n\n" + FOOTER
    assert "composition_without_axis" not in codes(vc05(Env(plan=query(step(output="composicion", group_by=g)), steps=(sr,), answer_md=md).input()))
