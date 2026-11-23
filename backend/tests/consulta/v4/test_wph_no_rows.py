"""WP-H: a valid perimeter that selects NO Book1 row has no figure. A ratio over no rows is undefined and an amount over
no rows is not a real zero: the answer says «{perimetro} no tiene filas en {periodo}.» (honest_no). It is distinct from
«no tiene actividad» (rows exist, every measure is 0, ISSUE-033). No model is called."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.pipeline import _no_rows
from tests.consulta.v4.e2e_support import ask, data_access, make_engine, s
from tests.consulta.v4.exec_support import CLIENT, flt, query, run, step, synthetic_repo

DISJOINT = {"op": "intersect", "args": [flt(CLIENT, "CLIENT-A"), flt(CLIENT, "CLIENT-B")]}


def _empty(plan: dict) -> bool:
    _ep, res = run(synthetic_repo(), plan)
    return _no_rows(res.result(res.shown[-1]))


@pytest.mark.parametrize("measure", ["Revenue", "CCI%"])
def test_a_disjoint_intersection_selects_no_rows(measure):
    assert _empty(query(step(measures=[{"key": measure}], perimeter=DISJOINT))) is True


def test_a_perimeter_with_rows_is_never_no_rows():
    assert _empty(query(step(measures=[{"key": "Revenue"}], perimeter=flt(CLIENT, "CLIENT-A")))) is False


def test_a_grouped_valor_is_not_the_no_rows_statement():
    plan = query(
        step(measures=[{"key": "Revenue"}], perimeter=DISJOINT, group_by=[{"kind": "dim", "name": CLIENT}])
    )
    assert _empty(plan) is False  # a table of groups says its own emptiness


@pytest.fixture(scope="module")
def eng(real_tools):
    return make_engine(data_access(real_tools))


def _plan(eng, q, measure):
    from tests.consulta.v4.test_wpf_sides import _set_ids

    a, b = _set_ids(eng, q)[:2]
    return {
        "type": "query",
        "steps": [s("valor", measures=[{"key": measure}], perimeter={"op": "intersect", "args": [
            {"op": "mention", "id": a}, {"op": "mention", "id": b}]})],
    }  # fmt: skip


@pytest.mark.data
@pytest.mark.parametrize("measure", ["Revenue", "CCI%"])
def test_data_a_disjoint_intersection_has_no_figure_and_is_not_verified_as_zero(eng, measure):
    q = f"{measure} de top clients que a la vez sean mid market"
    r = ask(eng, q, _plan(eng, q, measure))
    assert r.meta["outcome"] == "honest_no", (r.meta["outcome"], r.answer_md)
    assert "no tiene filas en" in r.answer_md, r.answer_md
    assert "0,00" not in r.answer_md and "k$" not in r.answer_md, r.answer_md


@pytest.mark.data
def test_data_a_perimeter_with_rows_still_answers_a_figure(eng):
    from tests.consulta.v4.test_wpf_sides import _set_ids

    q = "Revenue de top clients"
    (a,) = _set_ids(eng, q)[:1]
    plan = {
        "type": "query",
        "steps": [s("valor", measures=[{"key": "Revenue"}], perimeter={"op": "mention", "id": a})],
    }
    r = ask(eng, q, plan)
    assert r.meta["outcome"] == "verified" and "no tiene filas" not in r.answer_md, r.answer_md
