"""Golden G13 (root cause): «¿Cómo se reparte el Missing Revenue por Service Group?» listed each group with its share and never the
total those shares are taken from. A composition with shares states its total."""

from __future__ import annotations

import pytest

from tests.consulta.v4.e2e_support import REV, ask, data_access, make_engine, q1, s

OK = ("verified", "verified_with_assumption")
MISSING = {"key": "Missing Revenues"}
SG = {"kind": "dim", "name": "Service Group"}
SUB_CG = {"kind": "dim", "name": "Sub-CG"}


@pytest.mark.parametrize(
    "question",
    [
        "¿Cómo se reparte el Revenue por Sub-CG?",
        "Reparto de Revenue por Sub-CG",
        "Revenue por Sub-CG, en cuotas",
    ],
)
def test_a_composition_with_shares_states_its_total(tools, question):
    eng = make_engine(data_access(tools))
    r = ask(eng, question, q1(s("composicion", measures=[REV], group_by=[SUB_CG])))
    assert r.meta["outcome"] in OK, r.answer_md
    assert "%)" in r.answer_md and "Total: 2.350,00 k$" in r.answer_md, (
        r.answer_md
    )  # synthetic close: 1000 + 800 + 500 + 50


def test_a_one_row_composition_adds_no_total_line(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "Missing Revenue por Service Group", q1(s("composicion", measures=[MISSING], group_by=[SG])))
    assert r.answer_md.count("Total:") <= 1 and ("CON: 150,00 k$" in r.answer_md), r.answer_md


def test_a_composition_without_shares_says_no_total_line(tools):
    eng = make_engine(data_access(tools))
    plan = q1(
        s(
            "composicion",
            measures=[{"key": "Revenue", "vs": {"base": "plan", "form": "abs"}}],
            group_by=[SUB_CG],
        )
    )
    r = ask(eng, "Reparto de la desviación de Revenue por Sub-CG", plan)
    assert "Total:" not in r.answer_md or r.meta["outcome"] not in OK, r.answer_md
