"""Canonical form and `plan_hash` of a QPL plan (design §3.3 QV-30, §4.6 cache keys).

Two plans that mean the same thing get the same bytes: set-like nodes (union / intersect / and / or arguments,
`PFilter.values`) are flattened, de-duplicated and sorted; numbers are normalised (`-0.0` -> 0, integral floats ->
ints, 12 significant digits); strings are NFC; every default is written out, so an omitted field and its explicit
default are the same plan. Anything that changes the answer keeps its order: steps, measures, group_by, `sides`
(the display and the winner follow it), `show`, patch ops. Any semantic difference therefore changes the hash.

TRACE: docs/design/18-CONSULTA-V3-DESIGN.md §3.3 (QV-30), §4.6
"""

from __future__ import annotations

import hashlib
import json
import unicodedata
from typing import Any

from app.agents.consulta.v4.qpl.schema import QPL_VERSION, TURN_PLAN, Plan, parse_turn_plan

_SET_OPS = ("union", "intersect", "and", "or")


def _num(x: float | int) -> int | float:
    if isinstance(x, bool):
        return x
    f = float(f"{float(x):.12g}")
    if f == 0:
        return 0
    return int(f) if f == int(f) and abs(f) < 1e15 else f


def _key(node: Any) -> str:
    return json.dumps(node, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _leaves(node: dict, op: str) -> list[Any]:
    """The arguments of a tree of nested same-op nodes, at any depth."""
    out: list[Any] = []
    for a in node["args"]:
        out.extend(_leaves(a, op) if a.get("op") == op else [a])
    return out


def _set_op(node: dict, op: str) -> Any:
    """A ∪ (B ∪ C) = A ∪ B ∪ C, A ∪ A = A, ∪ over one argument is the argument, the universe is the identity of ∩.
    Flattening only happens when the result still fits the schema's 4 arguments; otherwise the arguments are kept
    as they are (sorted, de-duplicated), which is also what a second pass produces: the form stays idempotent."""
    flat = _leaves(node, op)
    if op == "intersect":
        flat = [a for a in flat if a != {"op": "all"}]
    uniq = {_key(a): a for a in flat}
    if len(uniq) > 4:  # cannot flatten: keep the (already normalised) arguments
        uniq = {_key(a): a for a in node["args"]}
    args = [uniq[k] for k in sorted(uniq)]
    if len(args) == 1:
        return args[0]
    if not args:
        return {"op": "all"}
    return {**node, "args": args}


def _norm(node: Any) -> Any:
    """Idempotent normaliser over the dumped (JSON-shaped) plan."""
    if isinstance(node, str):
        return unicodedata.normalize("NFC", node)
    if isinstance(node, (int, float)) and not isinstance(node, bool):
        return _num(node)
    if isinstance(node, list):
        return [_norm(x) for x in node]
    if not isinstance(node, dict):
        return node
    node = {k: _norm(v) for k, v in node.items()}
    op = node.get("op")
    if op in _SET_OPS:
        return _set_op(node, op)
    if op == "filter":
        vals = {("" if v is None else "v" + v) for v in node["values"]}  # None sorts first, distinct from ""
        node["values"] = [None if v == "" else v[1:] for v in sorted(vals)]
    if node.get("type") == "query":
        steps = node["steps"]
        if node["show"] == [steps[-1]["id"]]:
            node["show"] = []  # () already means "the last step"
    return node


def canonical(plan: Plan | dict | str) -> Plan:
    """The canonical plan (a valid plan again). Idempotent: ``canonical(canonical(p)) == canonical(p)`` (QV-30)."""
    p = parse_turn_plan(plan)
    return TURN_PLAN.validate_python(_norm(p.model_dump(mode="json")))


def canonical_json(plan: Plan | dict | str) -> str:
    """Stable text of the canonical plan: sorted keys, no whitespace, numbers normalised."""
    return _key(_norm(canonical(plan).model_dump(mode="json")))


def plan_hash(plan: Plan | dict | str) -> str:
    """sha256 (hex) of the canonical plan under the QPL version: the cache identity of a plan."""
    return hashlib.sha256(f"qpl/{QPL_VERSION}\n{canonical_json(plan)}".encode()).hexdigest()
