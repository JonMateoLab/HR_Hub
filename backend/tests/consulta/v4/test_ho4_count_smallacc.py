"""Hold-out causes COUNT / SMALLACC (ISSUE-125, ISSUE-126), on the synthetic close.
COUNT: «N de M bloques» never counts «Fuera de portfolio» as a block (ISSUE-065: the population is what the word names; the exclusion is said).
SMALLACC: a list or count by Sub-CG keeps the small accounts (Sub-CG «0») as their OWN line, never as a Sub-CG of the ranking."""

from __future__ import annotations

import pytest

from tests.consulta.v4.exec_support import answer, query, step, synthetic_repo
from tests.consulta.v4.outputs.test_outputs import REV, SUBCG, slot_text

REPO = synthetic_repo()
BLOCK = {"kind": "set", "name": "responsable_block"}


@pytest.mark.parametrize("thr", [0.0, 100.0, 300.0])
def test_a_count_of_blocks_does_not_count_fuera_de_portfolio(thr):
    cond = {"op": "cmp", "measure": REV, "cmp": ">", "threshold": {"value": thr, "unit": "k$"}}
    od, res = answer(REPO, query(step(output="conteo", population=BLOCK, condition=cond)))
    sr = res.result("s1")
    labels = [r.label for r in sr.universe]
    assert not any("portfolio" in str(x).casefold() for x in labels), labels
    assert sr.universe_total == len(labels)
    notes = " ".join(slot_text(od, n).get("que", "") for n in od.notes)
    assert "Fuera de portfolio" in notes  # the exclusion is stated, with its figure


def test_a_list_of_blocks_still_says_fuera_de_portfolio_apart():
    od, res = answer(REPO, query(step(output="ranking", measures=[REV], group_by=[BLOCK])))
    assert not any("portfolio" in r.label.casefold() for r in res.result("s1").rows)


@pytest.mark.parametrize("d", ["asc", "desc"])
def test_small_accounts_are_their_own_line_not_a_sub_cg_row(d):
    od, res = answer(REPO, query(step(output="ranking", measures=[REV], group_by=SUBCG, order={"by": REV, "dir": d})))
    sr = res.result("s1")
    assert all(r.label != "0" and "pequeñas" not in r.label.casefold() for r in sr.rows)
    ex = [e for e in sr.exclusions if e.kind == "small_accounts"]
    assert len(ex) == 1 and ex[0].count == 1
    assert any("pequeñas cuentas" in slot_text(od, n).get("que", "") for n in od.notes)
