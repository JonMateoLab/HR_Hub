"""`apply_patch` (design §6.3): each operation touches one hole, the result is canonical and re-validates (QV-27)."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.qpl import ValidationContext, canonical, load_catalog, parse_turn_plan, validate
from app.agents.consulta.v4.qpl.patch import BoundAtom, PatchError, apply_patch, fit_vs, patch_hook
from app.agents.consulta.v4.qpl.schema import Vs
from tests.consulta.v4.state.helpers import (
    CLIENT,
    REV,
    REV_PLAN_ABS,
    REV_PLAN_PCT,
    VS,
    atom_of,
    bound,
    convo,
    filt,
    ranking_by_client,
    state_with_ranking,
)

CAT = load_catalog()
BOUND = ValidationContext(level="bound")


def P(*ops, pop=0):
    return parse_turn_plan({"type": "patch", "pop": pop, "ops": list(ops)})


def S(q):
    return q.steps[0]


def valor(**kw):
    kw.setdefault("measures", [REV, REV_PLAN_ABS])
    kw.setdefault("perimeter", filt("Sub-CG", "LS"))
    return bound("valor", **kw)


def check(q):
    assert validate(q, CAT, BOUND) == [], validate(q, CAT, BOUND)
    assert canonical(q) == q  # canonical in, canonical out (QV-30)


# ---------------------------------------------------------------- measures
def test_replace_measure_swaps_the_key_everywhere_and_keeps_vs():
    out = apply_patch(valor(), P({"op": "replace_measure", "old": "Revenue", "new": {"key": "Sales"}}))
    assert [(m.key, m.vs and m.vs.form) for m in S(out).measures] == [("Sales", None), ("Sales", "abs")]
    assert S(out).perimeter == S(valor()).perimeter
    check(out)


def test_replace_measure_without_old_replaces_the_main_measure():
    out = apply_patch(valor(), P({"op": "replace_measure", "new": {"key": "Sales"}}))
    assert {m.key for m in S(out).measures} == {"Sales"}


def test_replace_measure_rewrites_order_and_condition_too():
    q = ranking_by_client()
    q = apply_patch(q, P({"op": "add_condition", "condition": {"op": "cmp", "measure": REV_PLAN_ABS, "cmp": "<",
                                                                 "threshold": {"value": 0}}}))  # fmt: skip
    out = apply_patch(q, P({"op": "replace_measure", "old": "Revenue", "new": {"key": "Sales"}}))
    s = S(out)
    assert s.order.by.key == "Sales" and s.order.by.vs.form == "abs"
    assert s.condition.measure.key == "Sales"
    check(out)


def test_margin_after_a_plan_variation_goes_in_pp():
    out = apply_patch(valor(), P({"op": "replace_measure", "new": {"key": "CCI%"}}))
    assert [(m.key, m.vs and m.vs.form) for m in S(out).measures] == [("CCI%", None), ("CCI%", "pp")]
    check(out)


def test_b2b_keeps_the_plan_comparison():
    out = apply_patch(valor(), P({"op": "replace_measure", "new": {"key": "B2B"}}))
    assert S(out).measures[1].key == "B2B" and S(out).measures[1].vs.base == "plan"
    check(out)


def test_a_measure_with_no_comparison_loses_its_vs_instead_of_inventing_one():
    out = apply_patch(valor(), P({"op": "replace_measure", "new": {"key": "Total Backlog"}}))
    assert [(m.key, m.vs) for m in S(out).measures] == [
        ("Total Backlog", None)
    ]  # backlog has no plan in Book1


def test_replace_measure_unknown_old_is_an_error():
    with pytest.raises(PatchError) as e:
        apply_patch(valor(), P({"op": "replace_measure", "old": "Sales", "new": {"key": "B2B"}}))
    assert e.value.error.code == "QV-27"


def test_set_measures_and_add_measure_dedupe():
    out = apply_patch(
        valor(),
        P(
            {"op": "set_measures", "measures": [{"key": "B2B"}]},
            {"op": "add_measure", "measure": {"key": "B2B"}},
        ),
    )
    assert S(out).measures == (
        parse_turn_plan(bound("valor", measures=[{"key": "B2B"}]).model_dump_json()).steps[0].measures[0],
    )


def test_set_vs_lfy_on_a_level_adds_the_comparison():
    q = valor(measures=[REV])
    out = apply_patch(q, P({"op": "set_vs", "vs": VS("lfy", "abs")}))
    assert [(m.key, m.vs and (m.vs.base, m.vs.form)) for m in S(out).measures] == [
        ("Revenue", None),
        ("Revenue", ("lfy", "abs")),
    ]
    check(out)


def test_set_vs_rewrites_the_existing_comparison_and_the_order_by():
    out = apply_patch(ranking_by_client(), P({"op": "set_vs", "vs": VS("lfy", "abs")}))
    s = S(out)
    assert all(m.vs is None or m.vs.base == "lfy" for m in s.measures) and s.order.by.vs.base == "lfy"
    check(out)


def test_set_vs_form_only_changes_the_form():
    out = apply_patch(ranking_by_client(), P({"op": "set_vs", "vs": VS("plan", "pct")}))
    assert {m.vs.form for m in S(out).measures if m.vs} == {"pct"}
    check(out)


def test_set_vs_null_strips_the_comparisons():
    out = apply_patch(ranking_by_client(), P({"op": "set_vs", "vs": None}))
    assert all(m.vs is None for m in S(out).measures) and S(out).order.by.vs is None


def test_set_vs_without_source_is_qv08():
    with pytest.raises(PatchError) as e:
        apply_patch(valor(measures=[{"key": "Total Backlog"}]), P({"op": "set_vs", "vs": VS("lfy", "abs")}))
    assert e.value.error.code == "QV-08"


def test_fit_vs():
    assert fit_vs("CCI%", Vs(base="plan", form="abs"), CAT) == Vs(base="plan", form="pp")
    assert fit_vs("Revenue", Vs(base="plan", form="pct"), CAT) == Vs(base="plan", form="pct")
    assert fit_vs("Total Backlog", Vs(base="plan", form="abs"), CAT) is None


# ---------------------------------------------------------------- perimeter
def block(member):
    return {"op": "set", "name": "responsable_block", "member": member}


def test_swap_replaces_only_the_atom_of_the_same_family():
    q = valor(perimeter={"op": "intersect", "args": [block("NS"), filt("Segment", "MM-PRD")]})
    atoms = {"m1": atom_of(None, block("JMP"), "set:responsable_block")}
    out = apply_patch(q, P({"op": "swap", "new": "m1"}), atoms=atoms)
    assert (
        S(out).perimeter
        == canonical(valor(perimeter={"op": "intersect", "args": [block("JMP"), filt("Segment", "MM-PRD")]}))
        .steps[0]
        .perimeter
    )
    check(out)


def test_swap_g_r6_keeps_every_other_filter():
    """«¿y ELE?» after «solo Accenture Edge» (Segment MM-PRD): the sibling swap keeps Segment (v2 bank MM-18)."""
    q = valor(
        perimeter={"op": "intersect", "args": [filt("Sub-Ind", "ASSOCIATED"), filt("Segment", "MM-PRD")]}
    )
    atoms = {"m1": atom_of(None, filt("Sub-Ind", "ELE"), "filter:Sub-Ind")}
    out = apply_patch(q, P({"op": "swap", "new": "m1"}), atoms=atoms)
    fams = {(a.dim, a.values) for a in S(out).perimeter.args}
    assert fams == {("Sub-Ind", ("ELE",)), ("Segment", ("MM-PRD",))}


def test_swap_with_a_reread_replaces_the_superseded_families_too():
    """C4.2: Transportation as MM-Cluster replaces the Cluster atom (and a later plain reading drops Segment)."""
    q = valor(perimeter=filt("Cluster", "Transportation"), measures=[REV])
    mm = {"op": "intersect", "args": [filt("MM-Cluster", "Transportation"), filt("Segment", "MM-PRD")]}
    out = apply_patch(q, P({"op": "swap", "new": "m1", "reading": "r2"}),
                      atoms={"m1": atom_of(None, mm, "filter:MM-Cluster", {"filter:Cluster"})})  # fmt: skip
    assert {a.dim for a in S(out).perimeter.args} == {"MM-Cluster", "Segment"}
    check(out)
    back = apply_patch(out, P({"op": "swap", "new": "m1"}),
                       atoms={"m1": atom_of(None, filt("Cluster", "Transportation"), "filter:Cluster",
                                            {"filter:MM-Cluster", "filter:Segment"})})  # fmt: skip
    assert (
        S(back).perimeter == S(q).perimeter
    )  # M30.T1: «¿y el cluster Transportation?» is the plain Cluster again


def test_swap_without_an_equivalent_atom_is_qv26():
    q = valor(perimeter=filt("Sub-CG", "LS"))
    with pytest.raises(PatchError) as e:
        apply_patch(
            q,
            P({"op": "swap", "new": "m1"}),
            atoms={"m1": atom_of(None, block("JMP"), "set:responsable_block")},
        )
    assert e.value.error.code == "QV-26"


def test_swap_with_an_unbound_mention_is_an_error():
    with pytest.raises(PatchError):
        apply_patch(valor(), P({"op": "swap", "new": "m9"}), atoms={})


def test_narrow_intersects_and_from_all_just_takes_the_new_atom():
    out = apply_patch(valor(perimeter={"op": "all"}), P({"op": "narrow", "perimeter": {"op": "mention", "id": "m1"}}),
                      atoms={"m1": atom_of(None, filt(CLIENT, "AIRBUS"), "filter:" + CLIENT)})  # fmt: skip
    assert S(out).perimeter.dim == CLIENT
    out2 = apply_patch(valor(), P({"op": "narrow", "perimeter": {"op": "mention", "id": "m1"}}),
                       atoms={"m1": atom_of(None, filt("Segment", "MM-PRD"), "filter:Segment")})  # fmt: skip
    assert {a.dim for a in S(out2).perimeter.args} == {"Sub-CG", "Segment"}
    check(out2)


def test_exclude_wraps_the_perimeter_in_a_not_within_it():
    out = apply_patch(valor(), P({"op": "exclude", "perimeter": {"op": "set", "name": "small_accounts"}}))
    p = S(out).perimeter
    assert p.op == "not" and p.arg.name == "small_accounts" and p.within.dim == "Sub-CG"
    check(out)
    again = apply_patch(out, P({"op": "exclude", "perimeter": {"op": "set", "name": "small_accounts"}}))
    assert again == out  # idempotent: not excluded twice


def test_exclude_from_the_whole_close_is_the_bare_complement():
    out = apply_patch(
        valor(perimeter={"op": "all"}),
        P({"op": "exclude", "perimeter": {"op": "set", "name": "small_accounts"}}),
    )
    assert S(out).perimeter.op == "not" and S(out).perimeter.within.op == "all"


def test_exclude_on_a_client_ranking_is_the_materiality_flag():
    """A ranking of clients already drops small accounts by policy: same ranking, flag explicit (v2 qset M29.T3)."""
    out = apply_patch(
        ranking_by_client(), P({"op": "exclude", "perimeter": {"op": "set", "name": "small_accounts"}})
    )
    assert (
        S(out).perimeter == S(ranking_by_client()).perimeter
        and S(out).materiality.exclude_small_accounts == "yes"
    )
    out2 = apply_patch(
        ranking_by_client(), P({"op": "exclude", "perimeter": {"op": "set", "name": "not_assigned"}})
    )
    assert S(out2).materiality.exclude_not_assigned == "yes"


def test_set_perimeter_substitutes_bound_mentions():
    out = apply_patch(valor(), P({"op": "set_perimeter", "perimeter": {"op": "mention", "id": "m1"}}),
                      atoms={"m1": atom_of(None, filt(CLIENT, "AIRBUS"), "filter:" + CLIENT)})  # fmt: skip
    assert S(out).perimeter.values == ("AIRBUS",)


# ---------------------------------------------------------------- group_by, condition, order, output, materiality
def test_group_by_output_order_like_c1_2():
    out = apply_patch(valor(), P(
        {"op": "set_group_by", "group_by": [{"kind": "dim", "name": CLIENT}]},
        {"op": "set_output", "output": "ranking"},
        {"op": "set_order", "order": {"by": REV_PLAN_ABS, "dir": "asc"}, "limit": 5},
    ))  # fmt: skip
    s = S(out)
    assert s.output == "ranking" and s.group_by[0].name == CLIENT and s.limit == 5 and s.order.dir == "asc"
    check(out)


def test_conditions_get_their_engine_unit_and_and_together():
    cond = {"op": "cmp", "measure": REV_PLAN_ABS, "cmp": "<", "threshold": {"value": 0}}
    out = apply_patch(ranking_by_client(), P({"op": "add_condition", "condition": cond}))
    t = S(out).condition.threshold
    assert (t.value, t.unit) == (0, "k$")  # QV-03: a bound threshold has value AND unit
    cond2 = {"op": "cmp", "measure": {"key": "CCI%"}, "cmp": "<", "threshold": {"value": 0}}
    out2 = apply_patch(out, P({"op": "add_condition", "condition": cond2}))
    assert S(out2).condition.op == "and" and {a.threshold.unit for a in S(out2).condition.args} == {
        "k$",
        "ratio",
    }
    check(out2)
    assert S(apply_patch(out2, P({"op": "set_condition", "condition": None}))).condition is None


def test_set_order_limit_none_clears_the_limit():
    out = apply_patch(
        ranking_by_client(),
        P({"op": "set_order", "order": {"by": REV_PLAN_ABS, "dir": "asc"}, "limit": None}),
    )
    assert S(out).limit is None


def test_output_valor_leaves_no_order_behind():
    out = apply_patch(ranking_by_client(), P({"op": "set_output", "output": "valor"}))
    assert S(out).order is None and S(out).limit is None


def test_set_output_comparar_needs_sides():
    with pytest.raises(PatchError):
        apply_patch(valor(), P({"op": "set_output", "output": "comparar"}))


def test_set_order_on_a_comparison_moves_the_winner():
    cmp_q = parse_turn_plan({"type": "query", "steps": [{"id": "s1", "output": "comparar", "measures": [REV_PLAN_ABS],
        "sides": {"perimeters": [filt("Cluster", "Pharma"), filt("Cluster", "Retail")], "winner": "none"}}]})  # fmt: skip
    out = apply_patch(
        cmp_q, P({"op": "set_order", "order": {"by": REV_PLAN_ABS, "dir": "asc"}, "limit": None})
    )
    assert S(out).sides.winner == "min"
    out = apply_patch(
        cmp_q, P({"op": "set_order", "order": {"by": REV_PLAN_ABS, "dir": "desc"}, "limit": None})
    )
    assert S(out).sides.winner == "max"
    check(out)


def test_set_materiality():
    out = apply_patch(ranking_by_client(), P({"op": "set_materiality", "materiality": {"min_base": "none"}}))
    assert S(out).materiality.min_base == "none"


def test_a_multi_step_focus_patches_the_shown_step_only():
    q = parse_turn_plan({"type": "query", "show": ["s2"], "steps": [
        {"id": "s1", "output": "valor", "measures": [REV]},
        {"id": "s2", "output": "valor", "measures": [{"key": "Sales"}]}]})  # fmt: skip
    out = apply_patch(q, P({"op": "replace_measure", "new": {"key": "B2B"}}))
    assert out.steps[0] == q.steps[0] and out.steps[1].measures[0].key == "B2B"


# ---------------------------------------------------------------- focus on shown rows (§6.3 «el segundo»)
def ref(select="nth", n=None, **kw):
    return {"op": "focus", "ref": {"turn": -1, "select": select, **({"n": n} if n else {}), **kw}}


def test_focus_nth_is_the_row_as_it_was_shown_inside_the_scope_it_was_computed_in():
    st = state_with_ranking(rows=("A", "B", "C", "D", "E"))
    out = apply_patch(
        st.focus.query,
        P(ref(n=2), {"op": "set_output", "output": "valor"}, {"op": "set_group_by", "group_by": []}),
        state=st,
    )
    p = S(out).perimeter
    assert {(a.dim, a.values) for a in p.args} == {("Sub-CG", ("LS",)), (CLIENT, ("B",))}
    assert S(out).output == "valor" and S(out).group_by == ()
    check(out)


def test_focus_replaces_a_filter_of_the_same_dimension_of_the_old_scope():
    st = state_with_ranking(rows=("A", "B"), perimeter=filt(CLIENT, "A", "B", "C"))
    out = apply_patch(
        st.focus.query, P(ref(select="last"), {"op": "set_output", "output": "valor"}), state=st
    )
    assert S(out).perimeter == canonical(bound(perimeter=filt(CLIENT, "B"))).steps[0].perimeter


def test_focus_first_worst_best_skip_small_accounts_and_use_the_shown_order():
    st = state_with_ranking(rows=("Not Assigned", "B", "C"))
    first = apply_patch(st.focus.query, P(ref("first")), state=st)
    assert CLIENT in {a.dim for a in S(first).perimeter.args} and ("B",) in {
        a.values for a in S(first).perimeter.args
    }
    # rows shown ascending (worst first): worst = first real row, best = last
    worst = apply_patch(st.focus.query, P(ref("worst")), state=st)
    best = apply_patch(st.focus.query, P(ref("best")), state=st)
    assert ("B",) in {a.values for a in S(worst).perimeter.args} and ("C",) in {
        a.values for a in S(best).perimeter.args
    }


def test_focus_worst_needs_a_known_order():
    from tests.consulta.v4.state.helpers import shown

    st = convo(valor(), (ranking_by_client(), [shown(2, ["A", "B"], order_dir=None)]))
    with pytest.raises(PatchError) as e:
        apply_patch(st.focus.query, P(ref("worst")), state=st)
    assert e.value.error.code == "QV-18"


def test_focus_named_matches_a_shown_row():
    st = state_with_ranking(rows=("AIRBUS", "SONAE"))
    atoms = {"m1": atom_of(None, filt(CLIENT, "sonae"), "filter:" + CLIENT)}
    out = apply_patch(st.focus.query, P(ref("named", mention="m1")), state=st, atoms=atoms)
    assert ("SONAE",) in {a.values for a in S(out).perimeter.args}
    with pytest.raises(PatchError):
        apply_patch(st.focus.query, P(ref("named", mention="m1")), state=st,
                    atoms={"m1": atom_of(None, filt(CLIENT, "OTHER"), "filter:" + CLIENT)})  # fmt: skip


def test_focus_errors_are_qv18():
    st = state_with_ranking(rows=("A", "B"))
    with pytest.raises(PatchError) as e:  # only two rows were shown
        apply_patch(st.focus.query, P(ref(n=3)), state=st)
    assert e.value.error.code == "QV-18"
    with pytest.raises(PatchError) as e:  # a patch has no steps of its own: turn 0 is not a result
        apply_patch(st.focus.query, P({"op": "focus", "ref": {"turn": 0, "select": "first"}}), state=st)
    assert e.value.error.code == "QV-18"


def test_without_a_state_the_reference_stays_a_reference_for_the_pipeline_to_resolve():
    out = apply_patch(state_with_ranking().focus.query, P(ref(n=1)))
    assert S(out).perimeter.op == "ref"


def test_focus_on_rows_of_another_load_is_refused_with_the_load_message():
    st = state_with_ranking(rows=("A", "B")).with_load("L2")
    with pytest.raises(PatchError) as e:
        apply_patch(st.focus.query, P(ref(n=1)), state=st)
    assert e.value.error.code == "QV-18" and "otra carga" in e.value.error.message_es


def test_focus_after_a_meta_turn_still_means_the_rows_the_user_sees():
    """§6.2: a meta answer in between displaces nothing; «el segundo» is still the second row of the ranking?
    The rows of a meta answer are shown too, so «turn -1» is the meta one and the user must say which: the focus ref
    points at `turn=-2` (the validator sees both)."""
    st = state_with_ranking(rows=("A", "B", "C")).after_meta(
        parse_turn_plan(
            {"type": "query", "steps": [{"id": "s1", "output": "meta", "meta": {"source": "alerts"}}]}
        )
    )
    with pytest.raises(PatchError):
        apply_patch(st.focus.query, P(ref(n=1)), state=st)  # turn -1 is the (row-less) meta answer
    out = apply_patch(
        st.focus.query, P({"op": "focus", "ref": {"turn": -2, "select": "nth", "n": 1}}), state=st
    )
    assert ("A",) in {a.values for a in S(out).perimeter.args}


# ---------------------------------------------------------------- the QV-27 hook
def test_patch_hook_is_the_validators_apply_patch():
    focus = valor()
    patch = P({"op": "set_output", "output": "ranking"})  # a ranking needs group_by or order (QV-12)
    got = validate(patch, CAT, ValidationContext(focus=focus, apply_patch=patch_hook()))
    assert got and got[0].code == "QV-27" and "QV-12" in got[0].message_es
    good = P(
        {"op": "set_group_by", "group_by": [{"kind": "dim", "name": CLIENT}]},
        {"op": "set_output", "output": "ranking"},
    )
    assert validate(good, CAT, ValidationContext(focus=focus, apply_patch=patch_hook())) == []


def test_patch_hook_threads_state_and_atoms():
    st = state_with_ranking(rows=("A", "B"))
    patch = P(ref(n=2), {"op": "set_output", "output": "valor"}, {"op": "set_group_by", "group_by": []})
    ctx = ValidationContext(
        focus=st.focus.query, results=st.result_infos(), load_id="L1", apply_patch=patch_hook(state=st)
    )
    assert validate(patch, CAT, ctx) == []


def test_boundatom_is_a_plain_value():
    assert (
        BoundAtom(
            perimeter=parse_turn_plan(bound(perimeter=filt("Sub-CG", "LS")).model_dump_json())
            .steps[0]
            .perimeter,
            family="filter:Sub-CG",
        ).replaces
        == frozenset()
    )


def test_pct_is_not_forced_when_the_catalog_has_it():
    out = apply_patch(valor(measures=[REV, REV_PLAN_PCT]), P({"op": "set_vs", "vs": VS("plan", "pct")}))
    assert [m.vs and m.vs.form for m in S(out).measures] == [None, "pct"]
