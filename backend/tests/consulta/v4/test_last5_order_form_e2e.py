"""Bank MT-17 (v4j-nightly): «Top 3 clientes por Sales vs plan, mejores» is ordered by the AMOUNT of the deviation unless the words ask for a relative one
(`qpl/orderform.py`). The translator wrote the order by % in v4j: the three best were tiny-plan clients at +1.500 %. SYNTHETIC close."""

from __future__ import annotations

import pytest

from tests.consulta.v4.e2e_support import VS, ask, data_access, make_engine, q1, s

OK = ("verified", "verified_with_assumption")
CLIENT = [{"kind": "dim", "name": "Master Client Level 1 Name"}]
SALES = {"key": "Sales"}
SALES_ABS = {"key": "Sales", "vs": VS("plan", "abs")}
SALES_PCT = {"key": "Sales", "vs": VS("plan", "pct")}


def _ask(eng, q):
    order = {"by": SALES_PCT, "dir": "desc"}
    return ask(
        eng,
        q,
        q1(s("ranking", measures=[SALES, SALES_ABS, SALES_PCT], group_by=CLIENT, order=order, limit=2)),
    )


@pytest.mark.parametrize(
    "q",
    [
        "Top 2 clientes por Sales vs plan, mejores",
        "Los 2 mejores clientes en Sales frente al plan",
        "dame los 2 clientes que más suben Sales vs plan",
    ],
)
def test_a_ranking_by_a_deviation_with_no_percentage_asked_is_ordered_by_the_amount(tools, q):
    eng = make_engine(data_access(tools))
    r = _ask(eng, q)
    assert r.meta["outcome"] in OK, r.answer_md
    assert "(abs)" in r.answer_md.split("\n")[0], r.answer_md


@pytest.mark.parametrize(
    "q",
    [
        "Top 2 clientes por Sales vs plan en %",
        "Los 2 que más cumplen el plan de Sales",
        "Top 2 clientes, desviación relativa de Sales vs plan",
    ],
)
def test_a_relative_ranking_keeps_the_percentage_order(q):
    from app.agents.consulta.v4.qpl.orderform import abs_order_unless_relative
    from app.agents.consulta.v4.qpl.schema import Axis, MeasureSpec, Order, Query, Step, Vs

    pct = MeasureSpec(key="Sales", vs=Vs(base="plan", form="pct"))
    st = Step(
        id="s1",
        output="ranking",
        measures=(pct,),
        group_by=(Axis(kind="dim", name="Sub-CG"),),
        order=Order(by=pct, dir="desc"),
        limit=2,
    )
    plan = Query(steps=(st,))
    assert abs_order_unless_relative(plan, q) is plan


def test_other_orders_and_outputs_are_untouched():
    from app.agents.consulta.v4.qpl.orderform import abs_order_unless_relative
    from app.agents.consulta.v4.qpl.schema import Axis, MeasureSpec, Order, Query, Step, Vs

    ax = (Axis(kind="dim", name="Sub-CG"),)
    lvl = MeasureSpec(key="Sales")
    by_level = Query(
        steps=(
            Step(id="s1", output="ranking", measures=(lvl,), group_by=ax, order=Order(by=lvl, dir="desc")),
        )
    )
    assert abs_order_unless_relative(by_level, "Top 3 por Sales vs plan") is by_level
    lfy = MeasureSpec(key="Revenue", vs=Vs(base="lfy", form="pct"))
    by_lfy = Query(
        steps=(
            Step(id="s1", output="ranking", measures=(lfy,), group_by=ax, order=Order(by=lfy, dir="desc")),
        )
    )
    assert abs_order_unless_relative(by_lfy, "Top 3 por Revenue vs año pasado") is by_lfy
