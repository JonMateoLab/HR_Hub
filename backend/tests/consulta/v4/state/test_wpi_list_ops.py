"""Trait 1 of the v2 -> v4 merge (ADR-0041): list operations over the rows the user was SHOWN («quédate solo con los
negativos», «¿cuántos están en positivo?», «el que más tiene», «¿cuánto suman estos?», «quita el último»). Every one is
resolved from `ShownResult.rows` through the recognisers (no model), never by re-running a different plan."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.qpl import load_catalog
from app.agents.consulta.v4.qpl.patch import apply_patch
from app.agents.consulta.v4.qpl.schema import PFilter, Query
from app.agents.consulta.v4.state.patches import Patch, recognize_followup
from tests.consulta.v4.state.helpers import (
    CLIENT,
    REV,
    REV_PLAN_ABS,
    REV_PLAN_PCT,
    bound,
    convo,
    filt,
    q,
    shown,
    state_with_ranking,
)

CAT = load_catalog()
ROWS = ("A", "B", "C", "D", "E")


def rec(text, state, *ms):
    return recognize_followup(q(text, *ms), state)


def plan_of(r, state) -> Query:
    """The canonical query the recogniser's plan stands for."""
    return (
        r.plan
        if isinstance(r.plan, Query)
        else apply_patch(state.focus.query, r.plan, state=state, catalog=CAT)
    )


def client_values(p) -> set[str]:
    """The clients a perimeter admits: the intersection of every client filter in it."""
    out: set[str] | None = None
    for a in getattr(p, "args", [p]):
        if isinstance(a, PFilter) and a.dim == CLIENT:
            out = set(a.values) if out is None else out & set(a.values)
    return out or set()


def listing(measures, order_by, rows=ROWS, limit=5):
    first = bound("valor", measures=[REV, REV_PLAN_ABS], perimeter=filt("Sub-CG", "LS"))
    rk = bound(
        "ranking",
        measures=measures,
        perimeter=filt("Sub-CG", "LS"),
        group_by=[{"kind": "dim", "name": CLIENT}],
        order={"by": order_by, "dir": "asc"},
        limit=limit,
    )
    return convo(first, (rk, [shown(2, list(rows))]))


NO_LIST = convo(bound("valor", measures=[REV, REV_PLAN_ABS], perimeter=filt("Sub-CG", "LS")))


# ---------------------------------------------------------------- «¿cuánto suman (estos / los N)?»
@pytest.mark.parametrize(
    "text", ["¿Cuánto suman estos?", "¿cuánto suman esos?", "¿cuánto suman los 5?", "¿y cuánto suman todos?"]
)
def test_sum_of_these_adds_exactly_the_rows_shown(text):
    st = state_with_ranking()
    r = rec(text, st)
    assert r is not None and r.row == "sum"
    out = plan_of(r, st).steps[0]
    assert out.output == "valor" and not out.group_by
    assert client_values(out.perimeter) == set(ROWS)
    assert any(op.op == "focus" for op in r.plan.ops)  # VC-15: a sum is a patch focused on the rows shown


def test_sum_of_the_first_n_adds_only_those_shown_rows():
    st = state_with_ranking()
    r = rec("¿cuánto suman los 3 primeros?", st)
    assert r is not None and r.row == "sum"
    assert client_values(plan_of(r, st).steps[0].perimeter) == {"A", "B", "C"}
    assert any(op.op == "focus" for op in r.plan.ops)


def test_sum_of_more_rows_than_were_shown_is_not_guessed():
    assert rec("¿cuánto suman los 9?", state_with_ranking()) is None


# ---------------------------------------------------------------- «¿cuántos están en positivo / negativo?»
@pytest.mark.parametrize(
    "text,cmp",
    [
        ("¿Cuántos están en positivo?", ">"),
        ("¿cuántos están en negativo?", "<"),
        ("¿cuántos son negativos?", "<"),
        ("¿y cuántos van en rojo?", "<"),
    ],
)
def test_count_by_sign_counts_among_the_rows_shown_never_the_whole_perimeter(text, cmp):
    st = listing([REV_PLAN_ABS, REV_PLAN_PCT], REV_PLAN_PCT)
    r = rec(text, st)
    assert r is not None and r.row == "count"
    out = plan_of(r, st).steps[0]
    assert out.output == "conteo" and out.condition is not None and out.condition.cmp == cmp
    assert out.condition.measure.vs is not None and out.condition.measure.vs.form in ("abs", "pp", "bps")
    assert client_values(out.perimeter) == set(ROWS)  # the 5 rows the user saw


# ---------------------------------------------------------------- «quita el último», «los N últimos»
@pytest.mark.parametrize(
    "text,left",
    [
        ("quita el último", {"A", "B", "C", "D"}),
        ("Quita el segundo", {"A", "C", "D", "E"}),
        ("¿y sin el último?", {"A", "B", "C", "D"}),
        ("los 2 últimos", {"D", "E"}),
    ],
)
def test_cutting_rows_works_on_the_rows_shown_in_their_order(text, left):
    st = state_with_ranking()
    r = rec(text, st)
    assert r is not None and r.row == "cut"
    out = plan_of(r, st).steps[0]
    assert out.output == "ranking" and out.group_by
    assert client_values(out.perimeter) == left
    assert any(op.op == "focus" for op in r.plan.ops)


def test_cutting_the_only_row_left_is_not_answered():
    st = listing([REV_PLAN_ABS], REV_PLAN_ABS, rows=("A",))
    assert rec("quita el último", st) is None


# ---------------------------------------------------------------- «el que más / menos tiene»
@pytest.mark.parametrize("text,dir_", [("el que más tiene", "desc"), ("¿cuál es el que menos tiene?", "asc")])
def test_the_one_with_most_or_least_is_a_one_row_cut_of_the_rows_shown(text, dir_):
    st = state_with_ranking()
    r = rec(text, st)
    assert r is not None and r.row == "extreme"
    out = plan_of(r, st).steps[0]
    assert out.limit == 1 and out.order is not None and out.order.dir == dir_
    assert out.order.by == REV_ORDER_BY
    assert client_values(out.perimeter) == set(ROWS)
    assert r.assumptions  # says which measure it ordered by


REV_ORDER_BY = state_with_ranking().focus.query.steps[0].order.by


def test_the_one_with_most_over_a_list_with_no_clear_measure_is_not_guessed():
    first = bound("valor", measures=[REV, REV_PLAN_ABS], perimeter=filt("Sub-CG", "LS"))
    rk = bound(
        "ranking",
        measures=[REV, {"key": "Sales"}],
        perimeter=filt("Sub-CG", "LS"),
        group_by=[{"kind": "dim", "name": CLIENT}],
        limit=5,
    )
    st = convo(first, (rk, [shown(2, list(ROWS))]))
    assert (
        rec("el que más tiene", st) is None
    )  # two plain measures, no order: which «tiene»? the translator asks


# ---------------------------------------------------------------- no list / not a list: nothing is invented
@pytest.mark.parametrize(
    "text",
    [
        "¿cuánto suman estos?",
        "¿cuántos están en negativo?",
        "quita el último",
        "el que más tiene",
        "solo los negativos",
        "los 3 primeros",
    ],
)
def test_without_a_list_shown_the_deterministic_path_stays_out(text):
    assert rec(text, NO_LIST) is None


# ---------------------------------------------------------------- already covered: pinned as regressions
def test_k26_1_keep_only_the_negatives_of_a_list_ordered_by_percentage_only():
    st = listing([REV_PLAN_PCT], REV_PLAN_PCT)
    r = rec("Quédate solo con los negativos.", st)
    assert r is not None and r.row == "sign"
    out = plan_of(r, st).steps[0]
    assert out.condition is not None and out.condition.cmp == "<"
    assert client_values(out.perimeter) == set(ROWS)  # the rows shown, not every negative of the perimeter


def test_the_first_n_of_the_list_is_a_top_n_of_the_same_ordering():
    st = state_with_ranking()
    r = rec("los 3 primeros", st)
    assert r is not None and r.row == "topn" and isinstance(r.plan, Patch)
    assert plan_of(r, st).steps[0].limit == 3


# ---------------------------------------------------------------- «¿cuáles?» after a count under a condition (qset2 C20#1)
MISSING = {"key": "Missing Revenues"}


def counted(rows=("A", "B", "C", "D"), measures=(MISSING,)):
    cond = {"op": "cmp", "measure": MISSING, "cmp": ">", "threshold": {"value": 100.0, "unit": "k$"}}
    cq = bound("conteo", measures=list(measures), population={"kind": "dim", "name": CLIENT}, condition=cond)
    return convo((cq, [shown(1, rows, perimeter={"op": "all"}, output="conteo", order_dir=None)]))


@pytest.mark.parametrize("text", ["cuales?", "¿cuáles?", "¿y cuáles son?", "quienes son"])
def test_which_after_a_count_lists_the_members_that_meet_the_condition(text):
    st = counted()
    r = rec(text, st)
    assert r is not None and r.row == "which_count", r
    out = plan_of(r, st).steps[0]
    assert out.output == "ranking" and out.condition is not None and out.condition.cmp == ">"
    assert out.limit == 4 and out.group_by[0].name == CLIENT and out.order.by.key == "Missing Revenues"


def test_which_without_a_count_or_a_condition_is_left_to_the_translator():
    assert rec("cuales?", state_with_ranking()) is None


def test_which_after_a_count_whose_measure_lives_only_in_the_condition():
    """The planner emits `measures: []` for «cuántos clientes con X > n» (qset2 C20 trace): rank by the measure tested."""
    st = counted(measures=())
    r = rec("cuales?", st)
    assert r is not None and r.row == "which_count", r
    out = plan_of(r, st).steps[0]
    assert out.order.by.key == "Missing Revenues" and out.condition is not None and out.limit == 4
