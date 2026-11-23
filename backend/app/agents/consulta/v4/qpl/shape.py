"""Shapes the translator writes in the wrong place of the same meaning, re-written once, deterministically, before validation.

`operations` (ADR-0003) is a variant of the B/(W) Plan deviation only. The translator sometimes writes it on the LEVEL («Revenue», variant
operations, no `vs`) for «el B/(W) Plan de Revenue en Operations»: QV-02 rejected it twice in a row and the turn ended in the fallback (bank AD-11).
A level in the Operations variant has no other meaning than that deviation, so it IS the deviation against the plan, in absolute form (the only form
the Operations column has). Anything else (a `vs` already there, a measure with no Operations column) is left for QV-02 to say.
"""

from __future__ import annotations

from typing import Any

from app.agents.consulta.v4.qpl.catalog import Catalog, load_catalog
from app.agents.consulta.v4.qpl.schema import Plan, parse_turn_plan


def _fix(node: Any, cat: Catalog, hit: list[bool]) -> Any:
    if isinstance(node, dict):
        if node.get("variant") == "operations" and node.get("vs") is None and "key" in node:
            target = cat.comparison_target(str(node["key"]), "plan", "abs")
            if target and cat.operations_variant(target):
                hit.append(True)
                return {**{k: _fix(v, cat, hit) for k, v in node.items()}, "vs": {"base": "plan", "form": "abs"}}
        return {k: _fix(v, cat, hit) for k, v in node.items()}
    if isinstance(node, list):
        return [_fix(v, cat, hit) for v in node]
    return node


def operations_shape(plan: Plan, cat: Catalog | None = None) -> Plan:
    """`plan` with every Operations LEVEL read as the Operations deviation against the plan; the same object when there is none."""
    if not hasattr(plan, "model_dump"):
        return plan
    hit: list[bool] = []
    data = _fix(plan.model_dump(mode="json"), cat or load_catalog(), hit)
    return parse_turn_plan(data) if hit else plan
