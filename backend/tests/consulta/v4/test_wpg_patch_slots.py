"""WP-G ISSUE-044: every patch op DECLARES the slots it touches, and the declaration is what `apply_patch` does."""

from __future__ import annotations

import typing

import pytest

from app.agents.consulta.v4.qpl import canonical, load_catalog, parse_turn_plan
from app.agents.consulta.v4.qpl.patch import apply_patch
from app.agents.consulta.v4.qpl.schema import PatchOp
from app.agents.consulta.v4.verify.checks import _STEP_SLOTS, PATCH_SLOTS
from tests.consulta.v4.state.helpers import CLIENT, REV, REV_PLAN_ABS, atom_of, bound, filt

CAT = load_catalog()
SALES = {"key": "Sales"}


def _op_names() -> set[str]:
    def classes(t):
        args = typing.get_args(t)
        if hasattr(t, "model_fields"):
            return [t]
        return [c for a in args for c in classes(a)]

    out: set[str] = set()
    for c in classes(PatchOp):
        out.update(typing.get_args(c.model_fields["op"].annotation))
    return out


def test_every_patch_op_of_the_schema_declares_its_slots():
    ops = _op_names() - {"focus"}  # `focus` re-points the whole query and has its own branch in VC-10
    assert ops, "the schema introspection found no ops"
    assert ops <= set(PATCH_SLOTS), f"ops without a slot declaration: {sorted(ops - set(PATCH_SLOTS))}"
    assert all(set(v) <= set(_STEP_SLOTS) for v in PATCH_SLOTS.values())


def _ranking():
    return bound(
        "ranking",
        measures=[REV, REV_PLAN_ABS],
        perimeter=filt("Sub-CG", "LS"),
        group_by=[{"kind": "dim", "name": CLIENT}],
        order={"by": REV_PLAN_ABS, "dir": "asc"},
        limit=5,
        condition={"op": "cmp", "measure": REV_PLAN_ABS, "cmp": "<", "threshold": {"value": 0, "unit": "k$"}},
    )


def _valor():
    return bound("valor", measures=[REV, REV_PLAN_ABS], perimeter=filt(CLIENT, "A"))


M1 = {"op": "mention", "id": "m1"}
CASES = {
    "set_measures": (_ranking, {"op": "set_measures", "measures": [SALES]}),
    "replace_measure": (_ranking, {"op": "replace_measure", "old": "Revenue", "new": SALES}),
    "add_measure": (_ranking, {"op": "add_measure", "measure": SALES}),
    "set_vs": (_ranking, {"op": "set_vs", "vs": {"base": "lfy", "form": "abs"}}),
    "swap": (_valor, {"op": "swap", "new": "m1"}),
    "set_perimeter": (_ranking, {"op": "set_perimeter", "perimeter": M1}),
    "narrow": (_ranking, {"op": "narrow", "perimeter": M1}),
    "exclude": (_ranking, {"op": "exclude", "perimeter": M1}),
    "compare_with": (_valor, {"op": "compare_with", "perimeter": M1}),
    "set_group_by": (_ranking, {"op": "set_group_by", "group_by": []}),
    "set_condition": (_ranking, {"op": "set_condition", "condition": None}),
    "add_condition": (
        _ranking,
        {
            "op": "add_condition",
            "condition": {"op": "cmp", "measure": REV, "cmp": ">", "threshold": {"value": 1, "unit": "k$"}},
        },
    ),
    "set_order": (_ranking, {"op": "set_order", "order": None, "limit": None}),
    "set_output": (_ranking, {"op": "set_output", "output": "valor"}),
    "set_materiality": (
        _ranking,
        {"op": "set_materiality", "materiality": {"exclude_small_accounts": "yes"}},
    ),
}


def test_the_probe_covers_every_declared_op():
    assert set(CASES) == set(PATCH_SLOTS)


@pytest.mark.parametrize("name", sorted(CASES))
def test_an_op_changes_no_slot_it_did_not_declare(name):
    make, op = CASES[name]
    focus = make()
    atoms = {"m1": atom_of(None, filt(CLIENT, "B"), f"filter:{CLIENT}", replaces=(f"filter:{CLIENT}",))}
    out = apply_patch(focus, parse_turn_plan({"type": "patch", "ops": [op]}), atoms=atoms, catalog=CAT)
    before, after = canonical(focus).steps[0], canonical(out).steps[0]
    changed = {s for s in _STEP_SLOTS if getattr(before, s) != getattr(after, s)}
    assert changed <= set(PATCH_SLOTS[name]), f"{name} changed {sorted(changed - set(PATCH_SLOTS[name]))}"


# ---------------------------------------------------------------- VC-10 with the declarations
def _vc10(patch, focus, plan):
    from app.agents.consulta.v4.qpl import ValidationContext
    from app.agents.consulta.v4.verify.checks import vc10
    from tests.consulta.v4.verify._fakes import Env

    e = Env(plan=plan, ctx=ValidationContext(level="bound", focus=focus), patch=patch)
    return vc10(e.input())


def test_a_compare_with_patch_passes_vc10():
    focus = _valor()
    patch = parse_turn_plan({"type": "patch", "ops": [{"op": "compare_with", "perimeter": M1}]})
    atoms = {"m1": atom_of(None, filt(CLIENT, "B"), f"filter:{CLIENT}")}
    out = apply_patch(focus, patch, atoms=atoms, catalog=CAT)
    assert [f.code for f in _vc10(patch, focus, out)] == []


def test_set_output_valor_that_clears_order_and_limit_passes_vc10():
    focus = _ranking()
    patch = parse_turn_plan(
        {
            "type": "patch",
            "ops": [
                {"op": "set_condition", "condition": None},
                {"op": "set_group_by", "group_by": []},
                {"op": "set_output", "output": "valor"},
            ],
        }
    )
    assert [f.code for f in _vc10(patch, focus, apply_patch(focus, patch, catalog=CAT))] == []


def test_an_op_with_no_slot_declaration_is_rejected_not_waved_through(monkeypatch):
    from app.agents.consulta.v4.verify import checks

    focus = _ranking()
    patch = parse_turn_plan({"type": "patch", "ops": [{"op": "set_condition", "condition": None}]})
    plan = apply_patch(focus, patch, catalog=CAT)
    monkeypatch.setattr(
        checks, "PATCH_SLOTS", {k: v for k, v in checks.PATCH_SLOTS.items() if k != "set_condition"}
    )
    assert "patch_op_without_slots" in [f.code for f in _vc10(patch, focus, plan)]
