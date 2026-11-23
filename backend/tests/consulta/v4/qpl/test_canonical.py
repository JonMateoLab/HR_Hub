"""Canonical form and plan_hash: same meaning -> same hash; any semantic difference -> another hash (QV-30)."""

from __future__ import annotations

import json
import random

from hypothesis import given, settings
from hypothesis import strategies as st

from app.agents.consulta.v4.qpl import canonical, canonical_json, parse_turn_plan, plan_hash

SETS = ("small_accounts", "not_assigned", "top_client", "mid_market", "industrial")


def leaf():
    return st.one_of(
        st.just({"op": "all"}),
        st.sampled_from(SETS).map(lambda n: {"op": "set", "name": n}),
        st.integers(1, 9).map(lambda i: {"op": "mention", "id": f"m{i}"}),
        st.lists(st.sampled_from(["LS", "RTL", "TRV", None, "0"]), min_size=1, max_size=4).map(
            lambda v: {"op": "filter", "dim": "Sub-CG", "values": v}
        ),
        st.sampled_from(["cg-lead", "top-clients", "clusters"]).map(lambda x: {"op": "lens", "lens": x}),
    )


perimeters = st.recursive(
    leaf(),
    lambda c: st.one_of(
        st.lists(c, min_size=2, max_size=3).map(lambda a: {"op": "union", "args": a}),
        st.lists(c, min_size=2, max_size=3).map(lambda a: {"op": "intersect", "args": a}),
        st.tuples(c, c).map(lambda t: {"op": "not", "arg": t[0], "within": t[1]}),
    ),
    max_leaves=6,
)
numbers = st.one_of(st.integers(-(10**6), 10**6), st.floats(-1e6, 1e6, allow_nan=False, allow_infinity=False))
conds = st.recursive(
    numbers.map(
        lambda v: {
            "op": "cmp",
            "measure": {"key": "Revenue"},
            "cmp": ">",
            "threshold": {"value": v, "unit": "k$"},
        }
    ),
    lambda c: st.one_of(
        st.lists(c, min_size=2, max_size=3).map(lambda a: {"op": "and", "args": a}),
        st.lists(c, min_size=2, max_size=3).map(lambda a: {"op": "or", "args": a}),
        c.map(lambda x: {"op": "not", "arg": x}),
    ),
    max_leaves=4,
)


@st.composite
def plans(draw):
    s = {
        "id": "s1",
        "output": "ranking",
        "measures": [{"key": "Revenue"}, {"key": "Sales", "vs": {"base": "plan", "form": "abs"}}],
        "perimeter": draw(perimeters),
        "group_by": [{"kind": "dim", "name": "Sub-CG"}],
        "limit": draw(st.one_of(st.none(), st.integers(1, 50))),
    }
    if draw(st.booleans()):
        s["condition"] = draw(conds)
    return {"type": "query", "steps": [s]}


def shuffle_sets(node, rnd: random.Random):
    """Reorder every set-like node (what the canonical form must not care about)."""
    if isinstance(node, list):
        return [shuffle_sets(x, rnd) for x in node]
    if not isinstance(node, dict):
        return node
    out = {k: shuffle_sets(v, rnd) for k, v in node.items()}
    if out.get("op") in ("union", "intersect", "and", "or"):
        rnd.shuffle(out["args"])
    if out.get("op") == "filter":
        rnd.shuffle(out["values"])
    return out


@settings(max_examples=150, deadline=None)
@given(plans())
def test_qv30_canonical_is_idempotent(p):
    c1 = canonical(p)
    assert canonical(c1) == c1
    assert canonical_json(c1) == canonical_json(p)
    assert plan_hash(c1) == plan_hash(p)


@settings(max_examples=150, deadline=None)
@given(plans(), st.randoms(use_true_random=False))
def test_set_order_does_not_change_the_hash(p, rnd):
    assert plan_hash(shuffle_sets(p, rnd)) == plan_hash(p)


@settings(max_examples=100, deadline=None)
@given(plans())
def test_roundtrip_through_json_keeps_the_hash(p):
    model = parse_turn_plan(p)
    assert plan_hash(json.loads(model.model_dump_json())) == plan_hash(model) == plan_hash(json.dumps(p))


@settings(max_examples=100, deadline=None)
@given(plans(), plans())
def test_different_canonical_forms_give_different_hashes(a, b):
    assert (canonical_json(a) == canonical_json(b)) == (plan_hash(a) == plan_hash(b))


def base(**kw):
    s = {"id": "s1", "output": "ranking", "measures": [{"key": "Revenue"}, {"key": "Sales"}],
         "group_by": [{"kind": "dim", "name": "Sub-CG"}, {"kind": "dim", "name": "Cluster"}], "limit": 3}  # fmt: skip
    s.update(kw)
    return {"type": "query", "steps": [s]}


def test_semantic_differences_change_the_hash():
    h = plan_hash(base())
    variants = [
        base(limit=4),
        base(limit=None),
        base(measures=[{"key": "Sales"}, {"key": "Revenue"}]),  # display order matters
        base(
            group_by=[{"kind": "dim", "name": "Cluster"}, {"kind": "dim", "name": "Sub-CG"}]
        ),  # nesting order
        base(output="composicion"),
        base(perimeter={"op": "set", "name": "top_client"}),
        base(time={"period": "q1"}),
        base(materiality={"exclude_small_accounts": "no"}),
        base(order={"by": {"key": "Revenue"}, "dir": "asc"}),
        base(order={"by": {"key": "Revenue"}, "dir": "desc"}),
        base(measures=[{"key": "Revenue", "vs": {"base": "plan", "form": "pct"}}, {"key": "Sales"}]),
        base(measures=[{"key": "Revenue", "vs": {"base": "lfy", "form": "pct"}}, {"key": "Sales"}]),
        base(measures=[{"key": "Revenue", "variant": "operations"}, {"key": "Sales"}]),
    ]
    hashes = {plan_hash(v) for v in variants} | {h}
    assert len(hashes) == len(variants) + 1


def test_numbers_are_normalised():
    def cond(v):
        return base(
            condition={
                "op": "cmp",
                "measure": {"key": "Revenue"},
                "cmp": ">",
                "threshold": {"value": v, "unit": "k$"},
            }
        )

    assert plan_hash(cond(1000)) == plan_hash(cond(1000.0)) == plan_hash(json.dumps(cond(1e3)))
    assert plan_hash(cond(-0.0)) == plan_hash(cond(0))
    assert plan_hash(cond(0.1 + 0.2)) == plan_hash(cond(0.3))
    assert plan_hash(cond(0.3)) != plan_hash(cond(0.31))
    assert plan_hash(cond(1000)) != plan_hash(cond(1001))


def test_cmp_direction_and_unit_are_semantic():
    def cond(op, u="k$"):
        return base(
            condition={
                "op": "cmp",
                "measure": {"key": "Revenue"},
                "cmp": op,
                "threshold": {"value": 5, "unit": u},
            }
        )

    assert len({plan_hash(cond(">")), plan_hash(cond("<")), plan_hash(cond(">", "k€"))}) == 3


def test_explicit_defaults_equal_omitted_fields():
    a = base()
    b = base(
        perimeter={"op": "all"},
        population=None,
        materiality={"min_base": "default"},
        time={"period": "loaded"},
    )
    b["show"] = ["s1"]
    assert plan_hash(a) == plan_hash(b)


def test_set_ops_flatten_dedupe_and_collapse():
    A, B, C = ({"op": "set", "name": n} for n in ("top_client", "mid_market", "industrial"))
    nested = base(perimeter={"op": "union", "args": [A, {"op": "union", "args": [C, B]}]})
    flat = base(perimeter={"op": "union", "args": [B, A, C]})
    assert plan_hash(nested) == plan_hash(flat)
    assert plan_hash(base(perimeter={"op": "union", "args": [A, A]})) == plan_hash(base(perimeter=A))
    assert plan_hash(base(perimeter={"op": "intersect", "args": [{"op": "all"}, A]})) == plan_hash(
        base(perimeter=A)
    )
    # union and intersect are different things
    assert plan_hash(base(perimeter={"op": "union", "args": [A, B]})) != plan_hash(
        base(perimeter={"op": "intersect", "args": [A, B]})
    )
    # `not` is not symmetric between its argument and its universe
    n1 = {"op": "not", "arg": A, "within": B}
    n2 = {"op": "not", "arg": B, "within": A}
    assert plan_hash(base(perimeter=n1)) != plan_hash(base(perimeter=n2))


def test_filter_values_are_a_set_and_blank_is_not_empty_text():
    f = lambda v: base(perimeter={"op": "filter", "dim": "Sub-CG", "values": v})  # noqa: E731
    assert plan_hash(f(["LS", "RTL", "LS"])) == plan_hash(f(["RTL", "LS"]))
    assert plan_hash(f([None, "LS"])) == plan_hash(f(["LS", None]))
    assert plan_hash(f([None])) != plan_hash(f([""]))
    assert plan_hash(f(["LS"])) != plan_hash(f(["LS", "RTL"]))


def test_unicode_normalisation_and_label_case():
    f = lambda v: base(perimeter={"op": "filter", "dim": "Sub-CG", "values": [v]})  # noqa: E731
    assert plan_hash(f("Pequeñas")) == plan_hash(f("Peque" + "ñ" + "as"))
    assert plan_hash(f("LS")) != plan_hash(f("ls"))


def test_patch_op_order_is_semantic_and_mention_ids_are_kept():
    a = {
        "type": "patch",
        "ops": [{"op": "set_output", "output": "ranking"}, {"op": "set_group_by", "group_by": []}],
    }
    b = {
        "type": "patch",
        "ops": [{"op": "set_group_by", "group_by": []}, {"op": "set_output", "output": "ranking"}],
    }
    assert plan_hash(a) != plan_hash(b)
    assert plan_hash({"type": "refusal", "policy": "role_play"}) != plan_hash(
        {"type": "refusal", "policy": "injection"}
    )
    m = lambda i: base(perimeter={"op": "mention", "id": i})  # noqa: E731
    assert plan_hash(m("m1")) != plan_hash(m("m2"))
