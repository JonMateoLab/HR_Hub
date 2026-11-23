"""Hold-out cause TOPN (ISSUE-116): a list cut to N rows also says the whole population's total and the rest, and declares «N de M»,
so a top-5 never reads as the whole. Synthetic close (4 Sub-CG)."""

from __future__ import annotations

import pytest

from tests.consulta.v4.exec_support import answer, query, step, synthetic_repo
from tests.consulta.v4.outputs.test_outputs import REV, SUBCG, slot_text

REPO = synthetic_repo()
SALES = {"key": "Sales"}


def _plan(measure, limit, d="desc", **kw):
    return query(step(output="ranking", measures=[measure], group_by=SUBCG, order={"by": measure, "dir": d}, limit=limit, **kw))


def _sent(od, tpl):
    return next((b for b in od.body if b.template == tpl), None)


@pytest.mark.parametrize("measure", [REV, SALES])
@pytest.mark.parametrize("limit,d", [(1, "desc"), (2, "desc"), (2, "asc")])
def test_a_cut_list_shows_the_total_of_the_whole_population_and_the_rest(measure, limit, d):
    od, res = answer(REPO, _plan(measure, limit, d))
    sr = res.result("s1")
    mid = sr.compiled.measures[0].id
    left = sum(r.cells[mid].value for r in sr.matched[limit:])
    assert len(sr.rows) == limit < sr.matched_total
    rest = _sent(od, "ranking.rest")
    assert rest is not None, [b.template for b in od.body]
    rf = {x.id: x for x in od.facts}[rest.slots["F_valor"]]
    assert rf.value == pytest.approx(left, abs=0.01)
    t = slot_text(od, rest)
    assert t["N"] == str(limit)  # N is declared with M
    assert t["M"] == str(sr.matched_total)


def test_a_complete_list_adds_no_rest_line():
    od, res = answer(REPO, _plan(REV, 10))
    assert _sent(od, "ranking.rest") is None and _sent(od, "ranking.cut") is None


def test_a_cut_list_of_a_non_additive_measure_adds_no_total():
    pct = {"key": "Revenue", "vs": {"base": "plan", "form": "pct"}}
    od, _ = answer(REPO, _plan(pct, 2))
    assert _sent(od, "ranking.rest") is None and _sent(od, "ranking.cut") is not None
