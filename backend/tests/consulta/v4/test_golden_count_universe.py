"""Golden G30 (decision of the controller, ISSUE-065): a count says «N de M» over the groups the condition can be EVALUATED on. A group whose
base (the denominator of the ratio) is under the materiality floor has no value to test: it is excluded AND out of M, as the note
«Excluye 1 grupo…» says. A group that shows 0,00 is evaluable and stays in M (ISSUE-064)."""

from __future__ import annotations

from app.agents.consulta.v4.execute.postops import Params
from tests.consulta.v4.exec_support import query, run, step, synthetic_repo

REPO = synthetic_repo()
CCI = {"key": "CCI%"}
COND = {"op": "cmp", "measure": CCI, "cmp": "<", "threshold": {"value": 0.25, "unit": "ratio"}}
POP = {"kind": "dim", "name": "Sub-CG"}


def _count(floor: float):
    p = Params(rank_min_base=floor, gilc_max_abs=1.0, gilc_min_py=50.0)
    _, res = run(REPO, query(step(output="conteo", population=POP, condition=COND)), params=p)
    return res.result("s1")


def test_a_group_under_the_base_floor_is_out_of_the_denominator():
    s = _count(100.0)  # the «0» bucket has Revenue 50: its CCI% has no base
    assert s.universe_total == 3 and s.matched_total == 1, (s.universe_total, s.matched_total)


def test_with_every_base_over_the_floor_nothing_changes():
    s = _count(50.0)
    assert s.universe_total == 4 and s.matched_total == 2


def test_the_answer_says_n_of_the_evaluated_groups(tools):
    from tests.consulta.v4.e2e_support import ask, data_access, make_engine, q1
    from tests.consulta.v4.e2e_support import s as st

    eng = make_engine(data_access(tools))
    r = ask(
        eng,
        "¿Cuántos Sub-CG tienen CCI% por debajo de 25 %?",
        q1(st("conteo", population=POP, condition={**COND, "threshold": {"number": "n1"}})),
    )
    assert r.meta["outcome"] in ("verified", "verified_with_assumption"), r.answer_md


def test_a_ranking_with_a_condition_counts_the_same_universe():
    p = Params(rank_min_base=100.0, gilc_max_abs=1.0, gilc_min_py=50.0)
    _, res = run(
        REPO, query(step(output="ranking", group_by=[POP], measures=[CCI], condition=COND)), params=p
    )
    s = res.result("s1")
    assert s.universe_total == 3 and s.matched_total == 1
