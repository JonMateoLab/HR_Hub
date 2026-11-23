"""Executor on the synthetic Book1: hand-computed figures (Revenue Top Client 1000 / LS 800 / I&S 500 / "0" 50,
plan 900 / 1000 / 450 / 400, two clients each, one Missing Revenues row of 150), inclusion-exclusion, post-ops, refs,
cache, parallelism and provenance."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.compile import compile_query
from app.agents.consulta.v4.compile.errors import ExecError
from app.agents.consulta.v4.execute.executor import Executor, RequestCache
from app.agents.consulta.v4.execute.model import Shown, StaticPrior
from app.agents.consulta.v4.execute.postops import Params
from app.agents.consulta.v4.qpl import load_catalog, parse_turn_plan
from tests.consulta.v4.exec_support import CLIENT, VS, flt, query, run, step, synthetic_repo

REPO = synthetic_repo()
REV = {"key": "Revenue"}
REV_PLAN = {"key": "Revenue", "vs": VS("plan", "abs")}
REV_PLAN_PCT = {"key": "Revenue", "vs": VS("plan", "pct")}
P = Params(rank_min_base=50.0, gilc_max_abs=1.0, gilc_min_py=50.0)


def total(res, sid="s1", mid="Revenue"):
    return res.result(sid).total[mid].value


def test_valor_total_and_variations():
    _, res = run(REPO, query(step(measures=[REV, REV_PLAN, REV_PLAN_PCT])))
    s = res.result("s1")
    assert s.total["Revenue"].value == pytest.approx(2350.0)
    assert s.total["Revenue@plan:abs"].value == pytest.approx(-400.0)
    assert s.total["Revenue@plan:pct"].value == pytest.approx(
        -400.0 / 2750.0
    )  # a ratio of SUMS, never a sum of ratios
    assert s.provenance.row_types == ("MMB",) and s.provenance.term_signs == (1,) and s.provenance.n_rows == 8


def test_union_counts_the_overlap_once_and_complement_is_exact():
    union = {
        "op": "union",
        "args": [{"op": "set", "name": "top_client"}, {"op": "set", "name": "mid_market"}],
    }
    _, res = run(REPO, query(step(measures=[REV], perimeter=union)))
    assert total(res) == pytest.approx(
        2350.0
    )  # Top Client (1000) is inside Mid Market (all rows): 3350 would be double counting
    nots = {"op": "not", "arg": flt("Sub-CG", "LS")}
    _, res = run(REPO, query(step(measures=[REV], perimeter=nots)))
    assert total(res) == pytest.approx(1550.0)
    two = {"op": "union", "args": [flt("Sub-CG", "Top Client"), flt("Sub-CG", "LS")]}
    _, res = run(REPO, query(step(measures=[REV], perimeter=two)))
    assert total(res) == pytest.approx(1800.0)


def test_intersection_of_client_and_set():
    p = {"op": "intersect", "args": [flt(CLIENT, "CLIENT-A"), {"op": "set", "name": "top_client"}]}
    _, res = run(REPO, query(step(measures=[REV], perimeter=p)))
    assert total(res) == pytest.approx(500.0)


def test_kpis_are_computed_after_the_combination():
    p = {"op": "union", "args": [flt("Sub-CG", "Top Client"), flt("Sub-CG", "LS")]}
    _, res = run(REPO, query(step(measures=[{"key": "CCI%"}], perimeter=p)))
    assert total(res, mid="CCI%") == pytest.approx(
        (300 + 200) / (1000 + 800)
    )  # not the average of 0.3 and 0.25


def test_ranking_orders_deviations_worst_first_and_names_the_excluded_bucket():
    ranking = step(output="ranking", measures=[REV_PLAN], group_by=[{"kind": "dim", "name": "Sub-CG"}])
    _, res = run(REPO, query(ranking))
    s = res.result("s1")
    assert [r.label for r in s.rows] == [
        "LS",
        "I&S",
        "Top Client",
    ]  # -200, +50, +100: ascending (default for a variation)
    ex = s.exclusions[0]
    assert (
        ex.kind == "small_accounts"
        and ex.count == 1
        and ex.cells["Revenue@plan:abs"].value == pytest.approx(-350.0)
    )
    assert s.rows_total == 4 and s.universe_total == 3
    assert s.total["Revenue@plan:abs"].value == pytest.approx(
        -400.0
    )  # the total still holds the excluded group


def test_explicit_order_abs_limit_and_matched_total():
    st = step(output="ranking", measures=[REV_PLAN], group_by=[{"kind": "dim", "name": "Sub-CG"}],
              order={"by": REV_PLAN, "dir": "abs"}, limit=2)  # fmt: skip
    _, res = run(REPO, query(st))
    s = res.result("s1")
    assert [r.label for r in s.rows] == ["LS", "Top Client"] and s.matched_total == 3  # |-200| > |100| > |50|
    assert s.limit == 2


def test_ties_are_broken_by_label_then_first_appearance():
    st = step(
        output="ranking",
        measures=[REV],
        group_by=[{"kind": "dim", "name": CLIENT}],
        order={"by": REV, "dir": "desc"},
    )
    _, res = run(REPO, query(st))
    assert [r.label for r in res.result("s1").rows] == ["CLIENT-A", "CLIENT-B"]  # equal revenue: by label


def test_ratio_order_applies_the_materiality_floor_and_lists_the_excluded():
    cci = {"key": "CCI%"}
    st = step(
        output="ranking",
        measures=[cci],
        group_by=[{"kind": "dim", "name": "Sub-CG"}],
        order={"by": cci, "dir": "asc"},
    )
    _, res = run(REPO, query(st), params=Params(600.0, 1.0, 50.0))
    s = res.result("s1")
    assert [r.label for r in s.rows] == [
        "LS",
        "Top Client",
    ]  # I&S (Revenue 500 < 600) is n/s; "0" is the small-accounts bucket
    kinds = {e.kind: e for e in s.exclusions}
    assert kinds["base"].count == 1 and kinds["base"].floor == 600.0 and kinds["small_accounts"].count == 1
    _, res = run(REPO, query(st), params=Params(10.0, 1.0, 50.0))
    assert [r.label for r in res.result("s1").rows] == ["I&S", "LS", "Top Client"]
    none = step(
        output="ranking",
        measures=[cci],
        group_by=[{"kind": "dim", "name": "Sub-CG"}],
        order={"by": cci, "dir": "asc"},
        materiality={"min_base": "none"},
    )
    _, res = run(REPO, query(none), params=Params(600.0, 1.0, 50.0))
    assert [r.label for r in res.result("s1").rows] == [
        "I&S",
        "LS",
        "Top Client",
    ]  # the user turned the floor off


def test_condition_lists_all_that_meet_and_counts_the_universe():
    cci = {"key": "CCI%"}
    cond = {"op": "cmp", "measure": cci, "cmp": "<", "threshold": {"value": 0.25, "unit": "ratio"}}
    st = step(output="conteo", population={"kind": "dim", "name": "Sub-CG"}, condition=cond)
    _, res = run(REPO, query(st), params=P)
    s = res.result("s1")
    assert (
        s.matched_total == 2
        and s.universe_total == 4
        and {r.label for r in s.rows} == {"I&S", "Pequeñas cuentas (sin cliente)"}
    )


def test_equality_to_zero_is_an_absolute_band():
    cond = {"op": "cmp", "measure": REV_PLAN, "cmp": "==", "threshold": {"value": 0.0, "unit": "k$"}}
    _, res = run(
        REPO, query(step(output="conteo", population={"kind": "dim", "name": "Sub-CG"}, condition=cond))
    )
    assert res.result("s1").matched_total == 0
    low = {"op": "cmp", "measure": REV, "cmp": "<", "threshold": {"value": 100.0, "unit": "k$"}}
    _, res = run(
        REPO, query(step(output="conteo", population={"kind": "dim", "name": "Sub-CG"}, condition=low))
    )
    assert res.result("s1").matched_total == 1  # only the "0" bucket (50)


def test_compound_condition_and_or_not():
    a = {"op": "cmp", "measure": REV, "cmp": ">", "threshold": {"value": 700.0, "unit": "k$"}}
    b = {"op": "cmp", "measure": {"key": "CCI%"}, "cmp": ">=", "threshold": {"value": 0.3, "unit": "ratio"}}
    for cond, want in (
        ({"op": "and", "args": [a, b]}, 1),  # Top Client only
        ({"op": "or", "args": [a, b]}, 2),  # Top Client, LS
        ({"op": "not", "arg": a}, 2),  # I&S, 0
    ):
        _, res = run(
            REPO,
            query(step(output="conteo", population={"kind": "dim", "name": "Sub-CG"}, condition=cond)),
            params=P,
        )
        assert res.result("s1").matched_total == want, cond["op"]


def test_condition_on_a_base_gated_ratio_counts_the_n_s_rows():
    cond = {"op": "cmp", "measure": {"key": "CCI%"}, "cmp": ">", "threshold": {"value": 0.0, "unit": "ratio"}}
    st = step(output="conteo", population={"kind": "dim", "name": "Sub-CG"}, condition=cond)
    _, res = run(REPO, query(st), params=Params(600.0, 1.0, 50.0))
    s = res.result("s1")
    assert (
        s.matched_total == 2 and s.excluded_ns == 2
    )  # I&S (500) and "0" (50) have a base below 600: n/s, not "meets"


def test_block_axis_folds_sub_ind_to_the_responsable():
    st = step(output="composicion", measures=[REV], group_by=[{"kind": "set", "name": "responsable_block"}])
    _, res = run(REPO, query(st))
    s = res.result("s1")
    got = {r.label: r.cells["Revenue"].value for r in s.universe}
    assert got == {
        "NS": pytest.approx(800.0),
        "JC": pytest.approx(500.0),
        "Fuera de portfolio": pytest.approx(1050.0),
    }
    assert sum(got.values()) == pytest.approx(
        total(res)
    )  # blocks + outside = total: the blocks partition Sub-Ind


def test_missing_revenues_row_type_does_not_make_groups():
    st = step(output="ranking", measures=[REV, {"key": "Missing Revenues"}], group_by=[{"kind": "dim", "name": CLIENT}],
              order={"by": REV, "dir": "desc"})  # fmt: skip
    _, res = run(REPO, query(st))
    s = res.result("s1")
    a = next(r for r in s.rows if r.label == "CLIENT-A")
    assert a.cells["Missing Revenues"].value == pytest.approx(150.0) and a.cells[
        "Revenue"
    ].value == pytest.approx(1175.0)
    assert s.total["Missing Revenues"].value == pytest.approx(150.0)


def test_comparar_sides_each_have_all_measures():
    sides = {"perimeters": [flt("Sub-CG", "LS"), flt("Sub-CG", "I&S")], "winner": "max"}
    _, res = run(REPO, query(step(output="comparar", measures=[REV, REV_PLAN], sides=sides)))
    s = res.result("s1")
    assert [x.cells["Revenue"].value for x in s.sides] == [pytest.approx(800.0), pytest.approx(500.0)]
    assert [x.cells["Revenue@plan:abs"].value for x in s.sides] == [
        pytest.approx(-200.0),
        pytest.approx(50.0),
    ]
    assert s.sides[0].text == "Sub-CG = LS" and s.sides[0].provenance.request_hashes


def test_step_reference_perimeter_uses_the_shown_rows_in_shown_order():
    q = query(
        step("s1", "ranking", measures=[REV], group_by=[{"kind": "dim", "name": "Sub-CG"}], order={"by": REV, "dir": "desc"}, limit=2),
        step("s2", "valor", measures=[REV], perimeter={"op": "ref", "ref": {"turn": 0, "step": "s1", "select": "all"}}),
        step("s3", "valor", measures=[REV], perimeter={"op": "ref", "ref": {"turn": 0, "step": "s1", "select": "nth", "n": 2}}),
        step("s4", "valor", measures=[REV], perimeter={"op": "ref", "ref": {"turn": 0, "step": "s1", "select": "last"}}),
        show=["s2", "s3", "s4"],
    )  # fmt: skip
    _, res = run(REPO, q)
    assert total(res, "s2") == pytest.approx(
        1800.0
    )  # select=all of a plain ranking = the list the user saw (TC + LS)
    assert total(res, "s3") == pytest.approx(800.0)  # the 2nd row AS SHOWN (LS)
    assert total(res, "s4") == pytest.approx(800.0)
    assert res.shown == ("s2", "s3", "s4")


def test_in_condition_keeps_the_rows_of_a_referenced_result():
    q = query(
        step("s1", "ranking", measures=[REV], group_by=[{"kind": "dim", "name": "Sub-CG"}], order={"by": REV, "dir": "desc"}, limit=2),
        step("s2", "ranking", measures=[REV_PLAN], group_by=[{"kind": "dim", "name": "Sub-CG"}], condition={"op": "in", "ref": {"turn": 0, "step": "s1"}}),
    )  # fmt: skip
    _, res = run(REPO, q)
    assert {r.label for r in res.result("s2").rows} == {"Top Client", "LS"}


def test_previous_turn_reference_reads_what_the_user_was_shown():
    prior = StaticPrior(
        {
            -1: {
                "s1": Shown(
                    "s1", ("Sub-CG",), (("LS",), ("I&S",), ("Top Client",)), load_id=REPO.current_load_id()
                )
            }
        }
    )
    p = {"op": "ref", "ref": {"turn": -1, "step": "last", "select": "nth", "n": 2}}
    _, res = run(REPO, query(step(measures=[REV], perimeter=p)), prior=prior)
    assert total(res) == pytest.approx(500.0)  # I&S, the row shown second, not whatever is second today
    stale = StaticPrior({-1: {"s1": Shown("s1", ("Sub-CG",), (("LS",),), load_id="OLD")}})
    with pytest.raises(ExecError) as e:
        run(REPO, query(step(measures=[REV], perimeter=p)), prior=stale)
    assert e.value.code == "CP-02" and "carga" in e.value.message
    with pytest.raises(ExecError):
        run(REPO, query(step(measures=[REV], perimeter=p)))  # no prior results at all


def test_empty_reference_is_an_empty_perimeter_with_zero_sums():
    prior = StaticPrior({-1: {"s1": Shown("s1", ("Sub-CG",), (), load_id=REPO.current_load_id())}})
    p = {"op": "ref", "ref": {"turn": -1, "step": "last", "select": "all"}}
    _, res = run(REPO, query(step(measures=[REV], perimeter=p)), prior=prior)
    assert total(res) == 0.0


def test_request_cache_second_run_is_all_hits_and_new_load_misses():
    cache = RequestCache()
    q = query(step(measures=[REV, REV_PLAN]))
    _, r1 = run(REPO, q, cache=cache)
    _, r2 = run(REPO, q, cache=cache)
    assert r1.n_cached == 0 and r2.n_cached == r2.n_requests == 1 and len(cache) == 1
    other = Executor(REPO, load_catalog(), cache=cache, load_id="OTHER")
    ep = compile_query(parse_turn_plan(q), load_catalog())
    with pytest.raises(ExecError):  # a different load id never sees the cached entry: it asks the repository
        other.run(ep)


def test_parallel_and_sequential_execution_agree():
    q = query(
        step("s1", "valor", measures=[REV]),
        step("s2", "valor", measures=[REV_PLAN], perimeter=flt("Sub-CG", "LS")),
        step("s3", "ranking", measures=[REV], group_by=[{"kind": "dim", "name": CLIENT}]),
        show=["s1", "s2", "s3"],
    )
    _, a = run(REPO, q, max_workers=4)
    _, b = run(REPO, q, max_workers=1)
    assert [(k, v.total and {m: c.value for m, c in v.total.items()}) for k, v in a.steps.items()] == [
        (k, v.total and {m: c.value for m, c in v.total.items()}) for k, v in b.steps.items()
    ]


def test_execution_is_deterministic():
    q = query(step(output="ranking", measures=[REV, REV_PLAN], group_by=[{"kind": "dim", "name": "Sub-CG"}]))
    _, a = run(REPO, q)
    _, b = run(REPO, q)
    assert [(r.key, {m: c.value for m, c in r.cells.items()}) for r in a.result("s1").rows] == [
        (r.key, {m: c.value for m, c in r.cells.items()}) for r in b.result("s1").rows
    ]


def test_provenance_lists_the_signed_requests():
    p = {"op": "union", "args": [flt("Sub-CG", "Top Client"), flt("Sub-CG", "LS")]}
    _, res = run(REPO, query(step(measures=[REV], perimeter=p)))
    pv = res.result("s1").provenance
    assert (
        pv.load_id == REPO.current_load_id()
        and sorted(pv.term_signs) == [1, 1]
        and len(set(pv.request_hashes)) == 2
    )


def test_gilc_gate_small_prior_year_is_not_significant():
    gilc = {"key": "Revenue", "vs": VS("lfy", "pct")}
    _, res = run(
        REPO,
        query(
            step(
                output="ranking",
                measures=[gilc],
                group_by=[{"kind": "dim", "name": "Sub-CG"}],
                order={"by": gilc, "dir": "desc"},
                limit=5,
            )
        ),
        params=Params(10.0, 1.0, 800.0),
    )
    rows = {r.label: r.cells["Revenue@lfy:pct"] for r in res.result("s1").universe}
    assert not rows["Top Client"].ns and rows["Top Client"].value == pytest.approx(
        1000 * 1.1 / (1000 * 0.9) - 1
    )
    ns = [c for c in rows.values() if c.ns]
    assert len(ns) == 2 and all(
        "base PY" in c.reason for c in ns
    )  # PY 720 / 450 < 800 k€: n/s with its base, kept (not dropped)


def test_plan_zero_percentage_is_ns_with_its_reason():
    _, res = run(
        REPO,
        query(
            step(
                measures=[{"key": "Revenue", "vs": VS("plan", "pct")}], perimeter=flt("Sub-CG", "Nonexistent")
            )
        ),
    )
    c = res.result("s1").total["Revenue@plan:pct"]
    assert c.ns and c.value == 0.0 and "plan 0" in c.reason


def test_unknown_label_gives_zero_not_an_error():
    _, res = run(REPO, query(step(measures=[REV], perimeter=flt(CLIENT, "NOBODY"))))
    assert total(res) == 0.0 and res.result("s1").provenance.n_rows == 0


def test_state_prior_maps_turn_offsets_to_turn_seq():
    from dataclasses import dataclass

    from app.agents.consulta.v4.execute.model import StatePrior

    @dataclass
    class R:  # duck-typed `state.ShownResult`
        turn_seq: int
        step: str
        group_dims: tuple
        rows: tuple
        load_id: str

    lid = REPO.current_load_id()
    prior = StatePrior(
        [R(2, "s1", ("Sub-CG",), (("LS",),), lid), R(3, "s1", ("Sub-CG",), (("I&S",), ("LS",)), lid)],
        turn_seq=3,
    )
    assert prior.get(-1, "last").rows == (
        ("I&S",),
        ("LS",),
    )  # state.turn_seq = turns done; the one answered is 4
    assert prior.get(-2, "s1").rows == (("LS",),) and prior.get(-3, "last") is None
    p = {"op": "ref", "ref": {"turn": -1, "step": "last", "select": "first"}}
    _, res = run(REPO, query(step(measures=[REV], perimeter=p)), prior=prior)
    assert total(res) == pytest.approx(500.0)


# ---------------------------------------------------------------- H5-4: thresholds carry their unit
def test_materiality_floor_is_compared_only_with_a_base_of_its_own_currency():
    p = Params(rank_min_base=100.0, gilc_max_abs=1.0, gilc_min_py=50.0, rank_min_base_eur=10.0)
    assert (p.floor_for("k$"), p.floor_for("k€")) == (100.0, 10.0)
    with pytest.raises(ValueError, match="otra moneda"):
        p.floor_for("ratio")  # no unit-less default
    with pytest.raises(ValueError, match="otra moneda"):
        Params(100.0, 1.0, 50.0).floor_for("k€")  # k€ floor not configured: never falls back to the k$ number


def test_base_gate_uses_the_k_eur_floor_for_a_k_eur_base_and_the_k_usd_floor_for_a_k_usd_base():
    from app.agents.consulta.v4.compile.measures import resolve_measure
    from app.agents.consulta.v4.execute.postops import base_gate
    from app.agents.consulta.v4.qpl import load_catalog
    from app.agents.consulta.v4.qpl.schema import MeasureSpec, Vs

    cat = load_catalog()
    p = Params(rank_min_base=100.0, gilc_max_abs=1.0, gilc_min_py=50.0, rank_min_base_eur=10.0)
    cci_plan = resolve_measure(MeasureSpec(key="CCI%"), cat)  # denominator Revenue: k$
    assert cci_plan.bases == ("Revenue",)
    assert base_gate(cci_plan, {"Revenue": 50.0}, p, cat)[1:] == ("k$", 100.0)  # 50 k$ < 100 k$
    cci_lfy = resolve_measure(MeasureSpec(key="CCI%", vs=Vs(base="lfy", form="pp")), cat)
    assert "Revenue Prior Year" in cci_lfy.bases
    got = base_gate(
        cci_lfy, {"Revenue": 500.0, "Revenue Prior Year": 50.0, "Revenue Restated": 500.0}, p, cat
    )
    assert got is None  # 50 k€ >= 10 k€: NOT excluded by the 100 k$ floor
    got = base_gate(cci_lfy, {"Revenue": 500.0, "Revenue Prior Year": 5.0, "Revenue Restated": 500.0}, p, cat)
    assert got is not None and got[1:] == ("k€", 10.0) and "k€" in got[0]


def test_params_yaml_declares_one_unit_per_threshold():
    from app.config_store.catalog import default_params

    units = {x["id"]: x["unit"] for x in default_params()["params"]}
    assert (units["rank_min_base"], units["rank_min_base_eur"], units["gilc_min_py"]) == ("k$", "k€", "k€")
