"""BoundQuery -> ExecPlan (design §5.1): measures to base columns by row type, perimeter to signed terms, axes to group
dimensions, request dedup, deferred steps, caps."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.compile import compile_query
from app.agents.consulta.v4.compile.compiler import MAX_REQUESTS, compile_step
from app.agents.consulta.v4.compile.errors import CompileError
from app.agents.consulta.v4.qpl import load_catalog, parse_turn_plan
from tests.consulta.v4.exec_support import CLIENT, VS, flt, query, step

CAT = load_catalog()


def comp(plan):
    return compile_query(parse_turn_plan(plan), CAT)


REV = {"key": "Revenue"}
REV_PLAN = {"key": "Revenue", "vs": VS("plan", "abs")}


def test_one_request_per_term_and_row_type_family():
    ep = comp(query(step(measures=[REV, REV_PLAN], perimeter=flt(CLIENT, "AIRBUS"))))
    cs = ep.steps[0]
    assert len(cs.requests) == 1 and cs.primary_family == "MMB"
    r = cs.requests[0].request
    assert (
        set(r.measures)
        == {
            "Revenue",
            "Revenue B/(W) Plan",
            "Revenue Plan",
        }  # + the plan value shown next to the deviation (2026-11-05)
        and r.row_types == ("MMB",)
        and r.match == "raw"
    )
    assert r.filters[CLIENT].include == ("airbus",)


def test_measures_of_two_row_types_are_two_requests_never_one_sum():  # K-060
    ep = comp(query(step(measures=[REV, {"key": "Missing Revenues"}])))
    fams = sorted(s.family for s in ep.steps[0].requests)
    assert fams == ["MMB", "Missing Revenues"]


def test_union_compiles_to_three_signed_requests():
    p = {"op": "union", "args": [{"op": "set", "name": "top_client"}, {"op": "set", "name": "mid_market"}]}
    ep = comp(query(step(measures=[REV], perimeter=p)))
    assert sorted(s.sign for s in ep.steps[0].requests) == [-1, 1, 1]


def test_not_of_a_set_is_one_request():
    ep = comp(
        query(step(measures=[REV], perimeter={"op": "not", "arg": {"op": "set", "name": "small_accounts"}}))
    )
    assert len(ep.steps[0].requests) == 1
    assert ep.steps[0].requests[0].request.filters["Sub-CG"].exclude == ("0",)


def test_identical_requests_are_deduplicated_across_sides():
    side = flt("Sub-CG", "LS")
    ep = comp(
        query(step(output="comparar", measures=[REV], sides={"perimeters": [side, side], "winner": "max"}))
    )
    assert len({s.hash for s in ep.steps[0].requests}) == 1 and len(ep.steps[0].requests) == 2


def test_group_by_axes_and_block_fold():
    ep = comp(
        query(step(output="ranking", measures=[REV], group_by=[{"kind": "set", "name": "responsable_block"}]))
    )
    cs = ep.steps[0]
    assert cs.request_dims == ("Sub-Ind",) and cs.axes[0].kind == "block"
    assert cs.requests[0].request.group_by == (
        "Sub-Ind",
    )  # folded to the block afterwards, not one request per member


def test_ranking_without_group_by_picks_the_default_dimension():
    assert comp(query(step(output="ranking", measures=[REV]))).steps[0].request_dims == ("Sub-CG",)
    scoped = comp(query(step(output="ranking", measures=[REV], perimeter=flt("Sub-CG", "LS"))))
    assert scoped.steps[0].request_dims == (
        CLIENT,
    )  # a scoped perimeter decomposes by client (v2 default_group_dim)


def test_measure_axis_requests_every_member_column():
    ep = comp(query(step(output="composicion", measures=[{"key": "Current FY Backlog"}],
                         group_by=[{"kind": "measure_axis", "name": "backlog_trimestre"}])))  # fmt: skip
    cols = set(ep.steps[0].requests[0].request.measures)
    assert {
        "Current FYQ1 Backlog",
        "Current FYQ2 Backlog",
        "Current FYQ3 Backlog",
        "Current FYQ4 Backlog",
    } <= cols
    assert ep.steps[0].request_dims == ()


def test_condition_and_order_measures_are_computed_even_if_not_shown():
    ep = comp(query(step(output="conteo", population={"kind": "dim", "name": CLIENT},
                         condition={"op": "cmp", "measure": {"key": "CCI%"}, "cmp": "<", "threshold": {"value": 0.0, "unit": "ratio"}})))  # fmt: skip
    cs = ep.steps[0]
    assert cs.shown == () and [m.id for m in cs.measures] == ["CCI%"]


def test_a_conteo_without_measures_gets_a_probe_for_its_groups():
    cs = comp(query(step(output="conteo", population={"kind": "dim", "name": CLIENT}))).steps[0]
    assert [m.id for m in cs.measures] == ["Revenue"] and cs.shown == ()


def test_reference_in_the_perimeter_defers_the_step_and_declares_its_dependency():
    q = query(
        step("s1", "ranking", measures=[REV], group_by=[{"kind": "dim", "name": CLIENT}], limit=2),
        step(
            "s2",
            "valor",
            measures=[REV],
            perimeter={"op": "ref", "ref": {"turn": 0, "step": "s1", "select": "all"}},
        ),
    )
    ep = comp(q)
    assert ep.steps[1].deferred and ep.steps[1].depends_on == ("s1",) and ep.steps[1].requests == ()
    last = comp(query(step("s1", "valor", measures=[REV]),
                      step("s2", "valor", measures=[REV], perimeter={"op": "ref", "ref": {"turn": 0, "step": "last"}})))  # fmt: skip
    assert last.steps[1].depends_on == ("s1",)


def test_condition_reference_is_a_dependency_but_not_deferred():
    q = query(
        step("s1", "ranking", measures=[REV], group_by=[{"kind": "dim", "name": CLIENT}]),
        step("s2", "ranking", measures=[REV], group_by=[{"kind": "dim", "name": CLIENT}],
             condition={"op": "in", "ref": {"turn": 0, "step": "s1"}}),
    )  # fmt: skip
    cs = comp(q).steps[1]
    assert cs.depends_on == ("s1",) and not cs.deferred and cs.requests


def test_over_eight_terms_and_over_24_requests_are_qv25():
    atoms = [flt("Sub-CG", "LS"), flt("Segment", "MM-PRD"), flt("Cluster", "Pharma"), flt("Sub-Ind", "LS")]
    with pytest.raises(CompileError) as e:
        comp(query(step(measures=[REV], perimeter={"op": "union", "args": atoms})))
    assert e.value.code == "QV-25"
    assert MAX_REQUESTS == 24


def test_other_period_has_no_source():
    with pytest.raises(CompileError) as e:
        comp(query(step(measures=[REV], time={"period": "other", "asked": "Mar"})))
    assert e.value.code == "QV-17"


def test_outputs_that_are_not_data_do_not_compile_to_requests():
    with pytest.raises(CompileError) as e:
        comp(query(step(output="aclarar", clarify={"slot": "metric"})))
    assert e.value.code == "CP-01"


def test_unmeasurable_vs_combination_is_qv08():
    with pytest.raises(CompileError) as e:
        comp(query(step(measures=[{"key": "Total Backlog", "vs": VS("plan", "abs")}])))
    assert e.value.code == "QV-08"


def test_bridge_asks_for_actual_and_plan_columns():
    cs = comp(
        query(step(output="puente", measures=[REV_PLAN], group_by=[{"kind": "dim", "name": "Sub-CG"}]))
    ).steps[0]
    assert {"Revenue", "Revenue Plan", "Revenue B/(W) Plan"} <= set(cs.requests[0].request.measures)


def test_compile_step_is_pure():
    s = parse_turn_plan(query(step(measures=[REV, REV_PLAN]))).steps[0]
    a, b = compile_step(s, CAT), compile_step(s, CAT)
    assert [r.hash for r in a.requests] == [r.hash for r in b.requests]
