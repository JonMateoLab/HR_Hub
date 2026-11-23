"""Synthetic users (2026-11-04), ISSUE-063: «quita el último» after a figure ABOUT a list («¿cuántos son?», «¿cuánto suman?»)
cut the list the user was shown, not the single figure in focus (the answer was «no tiene filas» while 12 rows were shown).

Unit lane on the invented close; the long list (above the default limit of 5) runs on the real close in the `-m data` lane."""

from __future__ import annotations

import pytest

from tests.consulta.v4.e2e_support import CLIENT, REV, REV_PLAN_ABS, ask, data_access, make_engine, q1, s
from tests.consulta.v4.test_wpi_list_ops_e2e import follow, listed  # noqa: F401  (the fixture: a two-client listing)

OK = ("verified", "verified_with_assumption")
SUBCG = [{"kind": "dim", "name": "Sub-CG"}]


def _head(md: str) -> str:
    return md.split("*Perímetro")[0].split("*Clientes")[0]


@pytest.mark.parametrize("figure", ["¿cuántos están en negativo?", "¿cuánto suman?", "¿cuántos son?"])
def test_cut_after_a_figure_about_the_list_cuts_the_list(listed, figure):  # noqa: F811
    eng, prev = listed
    r1 = follow(listed, figure)
    r2 = follow((eng, r1), "quita el último")
    assert "CLIENT-A" in r2.answer_md and "CLIENT-B" not in _head(r2.answer_md), r2.answer_md
    assert "no tiene filas" not in r2.answer_md


def test_cut_after_a_sum_of_a_list_with_an_excluded_bucket(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "los Sub-CG peores frente al plan", q1(s("ranking", measures=[REV, REV_PLAN_ABS], group_by=SUBCG,
                                                         order={"by": REV_PLAN_ABS, "dir": "asc"})))  # fmt: skip
    assert r.meta["outcome"] in OK and "Excluye la cartera de pequeñas cuentas" in r.answer_md, r.answer_md
    r2 = follow((eng, r), "¿cuánto suman?")
    r3 = follow((eng, r2), "quita el último")
    assert "no tiene filas" not in r3.answer_md and "Me quedo con 2 de las 3 filas" in r3.answer_md, (
        r3.answer_md
    )


@pytest.mark.data
def test_cut_after_count_and_sum_of_a_list_longer_than_the_default_limit(real_tools):
    eng = make_engine(data_access(real_tools))
    from tests.consulta.v4.test_wpb_data import start

    r = start(eng, "los 12 clientes de LS con peor revenue contra plan", "LS", measures=[REV, REV_PLAN_ABS],
              group_by=[{"kind": "dim", "name": CLIENT}], order={"by": REV_PLAN_ABS, "dir": "asc"}, limit=12)  # fmt: skip
    assert r.meta["outcome"] in OK, r.answer_md
    n = len(r.meta["state_json"]["results"][-1]["rows"])
    assert n == 12
    for figure in ("¿cuántos están en negativo?", "¿cuánto suman?"):
        r1 = follow((eng, r), figure)
        r2 = follow((eng, r1), "quita el último")
        rows = r2.meta["state_json"]["results"][-1]["rows"]
        assert "no tiene filas" not in r2.answer_md and len(rows) == n - 1, (figure, r2.answer_md)
