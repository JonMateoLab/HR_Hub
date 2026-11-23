"""Golden G04 / G19 (root cause, D-DESVIACION ISSUE-120): the decision covers «los que más se desvían», but two ordinary ways of
saying the same were left to the translator's direction: «con más desviación» and «top N … por desviación» (a ranking BY a
deviation, with no sign word). The translator chose the best-first order for the second (the clients that are ABOVE plan), a
different question. A ranking by a deviation with no sign word is the largest |deviation|, said «por valor absoluto»; one that
names a sign («peores», «por debajo») keeps the direction it was asked."""

from __future__ import annotations

import pytest

from tests.consulta.v4.e2e_support import REV_PLAN_ABS, ask, data_access, make_engine, q1, s
from tests.consulta.v4.outputs.test_outputs import SUBCG


def _plan(direction):
    return q1(
        s("ranking", measures=[REV_PLAN_ABS], group_by=SUBCG, order={"by": REV_PLAN_ABS, "dir": direction})
    )


@pytest.mark.parametrize(
    "q",
    [
        "¿Cuáles son los Sub-CG con más desviación vs plan en Revenue?",
        "Ranking de Sub-CG por desviación de Revenue vs plan",
        "Los Sub-CG, por desviación de Revenue frente al plan",
        "¿Qué Sub-CG tiene más desviación del plan en Revenue?",
    ],
)
@pytest.mark.parametrize("llm_dir", ["asc", "desc"])
def test_a_ranking_by_a_deviation_with_no_sign_word_is_by_absolute_value(tools, q, llm_dir):
    eng = make_engine(data_access(tools))
    r = ask(eng, q, _plan(llm_dir))
    assert not r.error, r.error
    assert '"dir": "abs"' in str(r.meta["plan_json"]).replace("'", '"'), r.meta["plan_json"]
    assert "por valor absoluto" in r.answer_md, r.answer_md


@pytest.mark.parametrize(
    "q",
    [
        "Los Sub-CG peores por desviación de Revenue vs plan",
        "Sub-CG por debajo del plan, por desviación de Revenue",
        "Los Sub-CG con mejor desviación de Revenue vs plan",
        "Los Sub-CG con más desviación negativa de Revenue vs plan",
    ],
)
def test_a_ranking_that_names_a_sign_keeps_the_direction_asked(tools, q):
    eng = make_engine(data_access(tools))
    r = ask(eng, q, _plan("asc"))
    assert '"dir": "abs"' not in str(r.meta["plan_json"]).replace("'", '"'), r.meta["plan_json"]


def test_a_ranking_by_another_measure_is_untouched(tools):
    eng = make_engine(data_access(tools))
    plan = q1(
        s(
            "ranking",
            measures=[{"key": "Revenue"}],
            group_by=SUBCG,
            order={"by": {"key": "Revenue"}, "dir": "desc"},
        )
    )
    r = ask(eng, "Ranking de Sub-CG por Revenue", plan)
    assert "por valor absoluto" not in r.answer_md, r.answer_md
