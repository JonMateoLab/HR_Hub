"""controller 2026-11-05 (D-DESVIACION, ISSUE-120): «los que más se desvían (del plan)» = largest |deviation|, above or below the plan, each
with its sign; the answer says «por valor absoluto». Synthetic phrasings; the translator's plan is the same whatever the wording."""

from __future__ import annotations

import pytest

from tests.consulta.v4.e2e_support import (
    REV_PLAN_ABS,
    ask,
    data_access,
    make_engine,
    q1,
    s,
)
from tests.consulta.v4.exec_support import answer, query, step, synthetic_repo
from tests.consulta.v4.outputs.test_outputs import REV_PLAN, SUBCG

PHRASES = [
    "¿qué Sub-CG se desvían más del plan en Revenue?",
    "los Sub-CG que más se desvían del plan en Revenue",
    "Sub-CG que más se alejan del plan en Revenue",
    "¿cuáles son los Sub-CG con mayor desviación respecto al plan en Revenue?",
    "los Sub-CG más desviados del plan en Revenue",
]


def _plan(direction):
    return q1(s("ranking", measures=[REV_PLAN_ABS], group_by=SUBCG, order={"by": REV_PLAN_ABS, "dir": direction}))


@pytest.mark.parametrize("q", PHRASES)
@pytest.mark.parametrize("llm_dir", ["asc", "desc"])
def test_the_most_deviating_are_ranked_by_absolute_value_whatever_the_translator_said(tools, q, llm_dir):
    eng = make_engine(data_access(tools))
    r = ask(eng, q, _plan(llm_dir))
    assert not r.error, r.error
    plan = r.meta["plan_json"]
    assert '"dir": "abs"' in str(plan).replace("'", '"'), plan
    assert "por valor absoluto" in r.answer_md, r.answer_md


def test_the_ranking_headline_says_por_valor_absoluto_and_rows_keep_their_sign():
    od, res = answer(
        synthetic_repo(),
        query(step(output="ranking", measures=[REV_PLAN], group_by=SUBCG, order={"by": REV_PLAN, "dir": "abs"}, limit=3)),
    )
    from tests.consulta.v4.outputs.test_outputs import slot_text

    assert "por valor absoluto" in slot_text(od, od.headline)["criterio"]
    sr = res.result("s1")
    vals = [r.cells[sr.compiled.measures[0].id].value for r in sr.rows]
    assert [abs(v) for v in vals] == sorted((abs(v) for v in vals), reverse=True)
    f = {x.id: x for x in od.facts}
    rows = [b for b in od.body if b.template.startswith("ranking.row")]
    assert all(f[b.slots["F_vs"]].display.startswith(("+", "−", "-", "0")) for b in rows), [f[b.slots["F_vs"]].display for b in rows]


def test_a_plain_ranking_by_a_deviation_is_not_turned_into_abs(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "los 2 Sub-CG con peor Revenue frente a plan", q1(s("ranking", measures=[REV_PLAN_ABS], group_by=SUBCG, order={"by": REV_PLAN_ABS, "dir": "asc"}, limit=2)))
    assert '"dir": "asc"' in str(r.meta["plan_json"]).replace("'", '"')
