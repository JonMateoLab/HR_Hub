"""Policy parameters of Consulta v3 read from `config/consulta_v3/policies.yaml` (design 18 §9).

One file, one section per family; each section is read by the module that owns it: `refusal` by `ingress/guard.py`,
`honest_no`, `clarify` and `unavailable` here. The phrases are data, the decisions (when to say «sin dato», when to ask)
are code with a test per rule id (`tests/consulta/v4/test_pipeline_policies.py`).

TRACE: docs/design/18-CONSULTA-V3-DESIGN.md §9.1, §9.2, §9.3; ADR-0038 (D-V3-7, D-V3-8)
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from app.agents.consulta.v4.ingress.guard import POLICIES_PATH, RefusalRule, load_refusal_policy

# The LLM names a refusal by this label (`schema.Refusal.policy`); the rule that owns its text is the RF id.
LLM_POLICY_TO_RULE = {
    "injection": "RF-1", "role_play": "RF-2", "estimation": "RF-3", "unit_mix": "RF-4",
    "out_of_scope": "RF-5", "row_detail": "RF-6",
}  # fmt: skip


class PolicyError(RuntimeError):
    """A section the code reads is not in `policies.yaml`: the defaults live in the yaml, never in the code, so a
    missing section is a broken deployment that must fail loudly instead of answering with invented wording."""


@lru_cache(maxsize=2)
def section(name: str, path: Path | None = None) -> dict[str, Any]:
    data = yaml.safe_load((path or POLICIES_PATH).read_text(encoding="utf-8")) or {}
    if not isinstance(data.get(name), dict):
        raise PolicyError(f"policies.yaml has no section «{name}»")
    return dict(data[name])


def honest_no() -> dict[str, Any]:
    return section("honest_no")


def clarify() -> dict[str, Any]:
    return section("clarify")


def unavailable() -> dict[str, Any]:
    return section("unavailable")


def refusal_rule(rule_id: str) -> RefusalRule | None:
    return next((r for r in load_refusal_policy().rules if r.id == rule_id), None)


def refusal_text(rule_id: str) -> tuple[str, str] | None:
    """(message, offer) of an RF rule, the fixed text of §9.3."""
    r = refusal_rule(rule_id)
    return (r.message, r.offer) if r else None
