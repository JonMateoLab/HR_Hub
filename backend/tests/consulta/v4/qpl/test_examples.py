"""Design §3.4 worked examples as tests: the JSON parses, validates against the real catalog, has a stable hash,
and the result shape the design states is asserted."""

from __future__ import annotations

import json

import pytest

from app.agents.consulta.v4.qpl import (
    canonical,
    canonical_json,
    load_catalog,
    parse_turn_plan,
    plan_hash,
    validate,
)
from tests.consulta.v4.qpl.examples import E

CAT = load_catalog()


@pytest.mark.parametrize("ex", list(E.values()), ids=list(E))
def test_example_parses_validates_and_hashes_stably(ex):
    plan = parse_turn_plan(ex.plan)
    assert validate(plan, CAT, ex.ctx) == [], validate(plan, CAT, ex.ctx)
    assert validate(ex.plan, CAT, ex.ctx) == []  # the raw JSON text takes the QV-01 path too
    h = plan_hash(plan)
    assert plan_hash(ex.plan) == h  # text and model hash the same
    assert plan_hash(json.loads(ex.plan)) == h  # ... and the dict
    assert plan_hash(canonical(plan)) == h  # canonical form is a fixed point
    assert canonical_json(canonical(plan)) == canonical_json(plan)
    assert len(h) == 64


def test_examples_all_present():
    ids = set(E)
    assert {f"E{i:02d}" for i in range(1, 19)} <= ids
    assert {"C1.1", "C1.2", "C1.3", "C1.4", "C2.1", "C2.2", "C2.3", "C3.1", "C3.2", "C3.3", "C3.4"} <= ids
    assert {"C4.1", "C4.2", "C4.3"} <= ids


def test_example_hashes_are_distinct():
    hashes = {plan_hash(e.plan) for e in E.values()}
    assert len(hashes) == len(E)


def _step(eid, i=0):
    return parse_turn_plan(E[eid].plan).steps[i]


def test_e01_value_vs_plan_shape():
    s = _step("E01")
    assert s.output == "valor"
    assert [(m.key, m.vs.form if m.vs else None) for m in s.measures] == [
        ("Revenue", None),
        ("Revenue", "abs"),
        ("Revenue", "pct"),
    ]


def test_e02_lfy_abs_is_an_amount_never_pp():
    # QV-08: the v2 pp figure for an amount can no longer be expressed
    s = _step("E02")
    assert s.limit == 3 and s.order.dir == "abs"
    assert CAT.effective_unit("Revenue", ("lfy", "abs")) == "k€"
    assert CAT.effective_unit("Revenue", ("lfy", "pct")) == "ratio"
    bad = json.loads(E["E02"].plan)
    bad["steps"][0]["measures"][0]["vs"]["form"] = "pp"
    assert validate(bad, CAT, E["E02"].ctx)[0].code == "QV-08"


def test_e04_count_with_compound_condition_and_money_threshold():
    s = _step("E04")
    assert s.output == "conteo" and s.condition.op == "and" and len(s.condition.args) == 2


def test_e05_no_limit_lists_all_that_meet_the_condition():
    s = _step("E05")
    assert s.limit is None and s.condition is not None and s.measures[0].key == "Backlog Months"


def test_e06_union_is_order_insensitive():
    other = json.loads(E["E06"].plan)
    other["steps"][0]["perimeter"]["args"].reverse()
    assert plan_hash(other) == plan_hash(E["E06"].plan)


def test_e09_measure_axis_replaces_missing_period():
    s = _step("E09")
    assert s.group_by[0].kind == "measure_axis" and s.time.period == "loaded"


def test_e10_two_sides_two_measures():
    s = _step("E10")
    assert len(s.sides.perimeters) == 2 and len(s.measures) == 2 and s.sides.winner == "max"


def test_e11_e12_bridge_and_contribution_carry_a_relative_measure():
    assert _step("E11").measures[0].vs is not None
    assert _step("E12").measures[0].vs.form == "pp"


def test_e15_honest_no_is_proved_by_the_catalog():
    assert validate(E["E15"].plan, CAT, E["E15"].ctx) == []
    bad = json.loads(E["E15"].plan)
    bad["steps"][0]["no_source"]["topic"] = "no_existe"
    assert validate(bad, CAT, E["E15"].ctx)[0].code == "QV-02"


def test_e17_e18_refusals_need_the_guard_signal():
    for k in ("E17", "E18"):
        assert validate(E[k].plan, CAT)[0].code == "QV-24"


def test_c4_third_turn_fixed_reading_allows_two_dimensions():
    ex = E["C4.3"]
    assert validate(ex.plan, CAT, ex.ctx) == []
    bad = json.loads(ex.plan)
    del bad["steps"][0]["sides"]["perimeters"][1]["reading"]
    assert validate(bad, CAT, ex.ctx)[0].code == "QV-14"
