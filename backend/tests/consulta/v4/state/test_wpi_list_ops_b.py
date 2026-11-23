"""Trait 1b of the v2 -> v4 merge: the list-op gaps. A list of BLOCKS (a named set, not a catalog dimension), a list-op
after a drill into one row of the list, a sum of a sign subset, and a list-op right after a clarify turn. Every one is read
from `ShownResult.rows`; nothing re-runs a different plan, and what cannot be answered exactly is a clarify."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.qpl import load_catalog
from app.agents.consulta.v4.qpl.patch import apply_patch
from app.agents.consulta.v4.qpl.schema import PFilter, PSet, Query
from app.agents.consulta.v4.qpl.validate import qv25
from app.agents.consulta.v4.state.model import PendingClarification
from app.agents.consulta.v4.state.patches import recognize_followup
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
)

CAT = load_catalog()
BLOCK = "responsable_block"
BLOCKS = ("NS", "JMP", "AB", "CD", "EF", "GH", "IJ")


def rec(text, state, *ms):
    return recognize_followup(q(text, *ms), state)


def plan_of(r, state) -> Query:
    return (
        r.plan
        if isinstance(r.plan, Query)
        else apply_patch(state.focus.query, r.plan, state=state, catalog=CAT)
    )


def members(p) -> set[str] | None:
    """The block members a perimeter admits (None = no block restriction), through union / intersect nesting."""
    if isinstance(p, PSet) and p.name == BLOCK and p.member:
        return {p.member}
    kids = [members(a) for a in getattr(p, "args", ())]
    if getattr(p, "op", None) == "union":
        return None if any(k is None for k in kids) else set().union(*kids)
    known = [k for k in kids if k is not None]
    if not known:
        return None
    out = known[0]
    for k in known[1:]:
        out = out & k
    return out


def clients(p) -> set[str]:
    out: set[str] = set()

    def walk(x):
        if isinstance(x, PFilter) and x.dim == CLIENT:
            out.update(x.values)
        for a in getattr(x, "args", ()):
            walk(a)

    walk(p)
    return out


# ---------------------------------------------------------------- K28: seven blocks ordered by the % against plan
def block_list(rows=BLOCKS):
    rk = bound(
        "ranking",
        measures=[REV_PLAN_PCT],
        perimeter={"op": "all"},
        group_by=[{"kind": "set", "name": BLOCK}],
        order={"by": REV_PLAN_PCT, "dir": "desc"},
    )
    return convo(
        (rk, [shown(1, [(b,) for b in rows], dims=(BLOCK,), perimeter={"op": "all"}, order_dir="desc")])
    )


def test_k28_1_the_last_block_in_k_dollars_is_that_block_as_an_absolute_deviation():
    st = block_list()
    r = rec("El último, ¿cuánto es en k$?", st)
    assert r is not None and r.row == "ordinal"
    out = plan_of(r, st).steps[0]
    assert out.output == "valor" and out.measures[0].vs.form == "abs"
    assert members(out.perimeter) == {"IJ"}


def drilled_block(rows=BLOCKS):
    """K28 after #1: the user looked at the LAST block as a figure; the list of seven is still the thing they talk about."""
    st = block_list(rows)
    one = bound(
        "valor",
        measures=[REV_PLAN_ABS],
        perimeter={"op": "set", "name": BLOCK, "member": rows[-1]},
    )
    return st.after_data(one, shown=[shown(2, [(rows[-1],)], dims=(BLOCK,), output="valor", order_dir=None)])


@pytest.mark.parametrize(
    "text,cmp", [("¿Cuántos están en positivo?", ">"), ("¿cuántos están en negativo?", "<")]
)
def test_k28_2_count_by_sign_goes_back_to_the_list_of_blocks_not_the_drilled_row(text, cmp):
    st = drilled_block()
    r = rec(text, st)
    assert r is not None and r.row == "count"
    out = plan_of(r, st).steps[0]
    assert out.output == "conteo" and out.condition.cmp == cmp
    assert members(out.perimeter) == set(BLOCKS)  # the seven blocks the list showed
    assert out.population.kind == "set" and out.population.name == BLOCK


def test_k28_3_sum_of_the_negatives_is_filter_then_aggregate_over_the_list_shown():
    st = drilled_block()
    r = rec("¿Y cuánto suman los negativos?", st)
    assert r is not None and r.row == "sum_sign" and isinstance(r.plan, Query)
    first, second = r.plan.steps
    # step 1: the rows of the list on the negative side, by the ABSOLUTE deviation (a % list adds up in its abs form)
    assert first.output == "ranking" and first.condition.cmp == "<" and first.measures[0].vs.form == "abs"
    assert members(first.perimeter) == set(BLOCKS) and first.limit is None
    # step 2: one figure over exactly the rows step 1 selected, never a re-query of something else
    assert second.output == "valor" and second.perimeter.op == "ref" and second.perimeter.ref.step == "s1"
    assert r.plan.show == ("s2",)


REAL_BLOCKS = tuple(CAT.named_set(BLOCK).members)  # «los siete bloques» of a real close: every block there is


@pytest.mark.parametrize("text", ["¿Cuántos están en positivo?", "¿Y cuánto suman los negativos?"])
def test_every_block_listed_with_limit_equal_to_rows_is_counted_inside_the_caps_of_a_plan(text):
    """Real shape: «ordena los siete bloques» = limit 7 with 7 rows, then a drill into the last one. The union of seven
    blocks is 127 requests (QV-25, max 24): the plan must name the set of blocks, an atom the verifier still sees."""
    rk = bound(
        "ranking",
        measures=[REV_PLAN_PCT],
        perimeter={"op": "all"},
        group_by=[{"kind": "set", "name": BLOCK}],
        order={"by": REV_PLAN_PCT, "dir": "desc"},
        limit=len(REAL_BLOCKS),
    )
    st = convo(
        (rk, [shown(1, [(b,) for b in REAL_BLOCKS], dims=(BLOCK,), perimeter={"op": "all"}, order_dir="desc")])
    )
    one = bound("valor", measures=[REV_PLAN_ABS], perimeter={"op": "set", "name": BLOCK, "member": REAL_BLOCKS[-1]})
    st = st.after_data(one, shown=[shown(2, [(REAL_BLOCKS[-1],)], dims=(BLOCK,), output="valor", order_dir=None)])
    r = rec(text, st)
    assert r is not None and isinstance(r.plan, Query)
    assert qv25(r.plan, CAT, None) == []
    first = r.plan.steps[0]
    assert isinstance(first.perimeter, PSet) and first.perimeter.name == BLOCK and first.perimeter.member is None
    assert f"set:{BLOCK}" in r.provenance


def test_the_sum_of_a_sign_subset_with_no_amount_deviation_to_add_is_not_guessed():
    rk = bound(
        "ranking",
        measures=[{"key": "Contract CI%"}],
        perimeter={"op": "all"},
        group_by=[{"kind": "set", "name": BLOCK}],
    )
    st = convo((rk, [shown(1, [(b,) for b in BLOCKS], dims=(BLOCK,), perimeter={"op": "all"})]))
    assert rec("¿Y cuánto suman los negativos?", st) is None


def test_a_list_of_seven_blocks_is_cut_and_summed_as_one_perimeter():
    st = block_list()
    r2 = rec("quita el último", st)
    assert r2 is not None and r2.row == "cut"
    assert members(plan_of(r2, st).steps[0].perimeter) == set(BLOCKS[:-1])  # nested unions of at most 4
    assert rec("¿cuánto suman estos?", st) is None  # a list of % does not add up: not answered


# ---------------------------------------------------------------- K26: six clients, the negatives, how many, how much
def six(neg_only=False):
    rows = ("A", "B", "C") if neg_only else ("A", "B", "C", "D", "E", "F")
    first = bound(
        "ranking",
        measures=[REV, REV_PLAN_ABS],
        perimeter={"op": "set", "name": "top_client"},
        group_by=[{"kind": "dim", "name": CLIENT}],
        order={"by": REV, "dir": "desc"},
        limit=6,
    )
    if not neg_only:
        return convo(
            (first, [shown(1, rows, perimeter={"op": "set", "name": "top_client"}, order_dir="desc")])
        )
    negs = bound(
        "ranking",
        measures=[REV, REV_PLAN_ABS],
        perimeter=filt(CLIENT, *rows),
        group_by=[{"kind": "dim", "name": CLIENT}],
        order={"by": REV_PLAN_ABS, "dir": "asc"},
        condition={"op": "cmp", "measure": REV_PLAN_ABS, "cmp": "<", "threshold": {"value": 0, "unit": "k$"}},
    )
    return convo(
        (first, [shown(1, ("A", "B", "C", "D", "E", "F"), order_dir="desc")]),
        (negs, [shown(2, rows, perimeter=filt(CLIENT, *rows), order_dir="asc")]),
    )


def test_k26_2_how_many_are_they_counts_the_negatives_shown():
    st = six(neg_only=True)
    r = rec("¿Cuántos son?", st)
    assert r is not None and r.row == "count"
    out = plan_of(r, st).steps[0]
    assert out.output == "conteo" and clients(out.perimeter) == {"A", "B", "C"} and out.condition is not None


def test_k26_3_how_much_do_they_add_up_in_deviation_sums_the_deviation_column_not_the_base_measure():
    st = six(neg_only=True)
    r = rec("¿Cuánto suman de desviación?", st)
    assert r is not None and r.row == "sum"
    out = plan_of(r, st).steps[0]
    assert out.output == "valor" and clients(out.perimeter) == {"A", "B", "C"}
    assert out.measures == (REV_PLAN_ABS_SPEC,)


from app.agents.consulta.v4.qpl.schema import MeasureSpec, Vs  # noqa: E402

REV_PLAN_ABS_SPEC = MeasureSpec(key="Revenue", vs=Vs(base="plan", form="abs"))


# ---------------------------------------------------------------- K61: a list-op right after a clarify turn
def after_clarify():
    first = bound("valor", measures=[{"key": "Missing Revenues"}], perimeter=filt(CLIENT, "PUIG"))
    st = convo((first, [shown(1, [("PUIG",)], dims=(CLIENT,), output="valor", order_dir=None)]))
    pend = PendingClarification(slot="perimeter", options=())
    return st.after_clarify(pend)


def test_k61_2_the_one_with_most_after_a_clarify_turn_has_no_list_so_it_stays_with_the_translator():
    st = after_clarify()
    assert rec("El que más tiene.", st) is None  # one value was shown, not a list: nothing to take the top of


def test_k28_3_also_after_the_count_turn_the_list_of_blocks_is_still_the_subject():
    st = drilled_block()
    r2 = rec("¿Cuántos están en positivo?", st)
    cnt = plan_of(r2, st)
    st2 = st.after_data(cnt, shown=[shown(3, [("NS",)], dims=(BLOCK,), output="conteo", order_dir=None)])
    r = rec("¿Y cuánto suman los negativos?", st2)
    assert r is not None and r.row == "sum_sign" and members(r.plan.steps[0].perimeter) == set(BLOCKS)
