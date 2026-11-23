"""Visualizer (step 4, deterministic): intent / finding kind -> components, driven by config/visual_policy.yaml.

The policy decides WHICH component and WHY; a `ComponentFactory` builds it (v2 reuses the v1 tool builders for
kpi / table / alert_list and builds bar / waterfall / stacked_bar / line natively from the findings, so a chart can
never disagree with the facts). The writer only places the components it is given.

Rules: first matching rule per (intent, finding); max 2 components per answer; never a chart for a single number
(a chart needs >= 2 drawn points, enforced here whatever the rules say); a line only if more than one period exists.

TRACE: REQ FR-13 (TDS §7); ADR-0007, ADR-0025
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any, Protocol

import yaml
from pydantic import BaseModel, Field

from app.analysis.contracts import Component, ComponentChoice, Evidence, Finding, Plan
from app.paths import CONFIG_DIR

POLICY_PATH = CONFIG_DIR / "visual_policy.yaml"


class When(BaseModel):
    intent: str | None = None
    finding: str
    min_groups: int | None = None
    max_groups: int | None = None
    min_points: int | None = None  # data points the component would actually draw (fit audit #4)
    max_points: int | None = None
    min_periods: int | None = None
    section: str | None = None  # finding.data["section"] (actions: alertas | clientes ...)


class Spec(BaseModel):
    type: str
    kind: str | None = None
    order: str | None = None


class Rule(BaseModel):
    id: str
    when: When
    component: Spec
    reason: str


class Policy(BaseModel):
    version: int
    max_components: int = 2
    rules: list[Rule] = Field(default_factory=list)


@lru_cache(maxsize=4)
def load_policy(path: Path | None = None) -> Policy:
    return Policy.model_validate(yaml.safe_load((path or POLICY_PATH).read_text(encoding="utf-8")))


class ComponentFactory(Protocol):
    def build(self, rule: Rule, plan: Plan, finding: Finding, evidence: Evidence) -> Component | None: ...


def _groups(f: Finding) -> int:
    return int(f.data.get("group_count") or len(f.data.get("groups") or f.data.get("points") or []))


MIN_CHART_POINTS = (
    2  # a chart with fewer drawn points is a number in a box: value / KPI instead (fit audit #4)
)


def _points(f: Finding) -> int | None:
    """Points a chart built from this finding would draw (what is SHOWN, not the groups the query saw)."""
    d = f.data
    for key in ("points", "steps", "groups"):
        if key in d:
            return len(d[key] or [])
    return None  # the finding carries no drawable series (rules fall back on group counts)


def _matches(rule: Rule, plan: Plan, f: Finding, evidence: Evidence) -> bool:
    w = rule.when
    if w.finding != f.kind or (w.intent and w.intent != plan.intent):
        return False
    if f.kind == "comparison" and f.data.get("role") == "spread":
        return False  # the spread finding carries no chart data
    if w.section is not None and f.data.get("section") != w.section:
        return False
    if f.kind == "causes" and not f.data.get("rows"):
        return False  # only the first causes finding carries the table rows
    if rule.component.kind == "stacked_bar" and f.data.get("shares") is False:
        return False  # mixed signs: no shares, so no stacked bar (the values are in the text)
    n = _groups(f)
    pts = _points(f)
    if pts is None:
        pts = n
    elif rule.component.type == "chart" and pts < MIN_CHART_POINTS:
        return False  # hard floor, whatever the rule says: never a chart with 1 data point
    if w.min_points is not None and pts < w.min_points:
        return False
    if w.max_points is not None and pts > w.max_points:
        return False
    if w.min_groups is not None and n < w.min_groups:
        return False
    if w.max_groups is not None and n > w.max_groups:
        return False
    return not (w.min_periods is not None and evidence.periods < w.min_periods)


def select_rules(
    plan: Plan, evidence: Evidence, findings: list[Finding], policy: Policy | None = None
) -> list[tuple[Rule, Finding]]:
    """The (rule, finding) pairs the policy asks for: first matching rule per finding, capped at max_components."""
    pol = policy or load_policy()
    out: list[tuple[Rule, Finding]] = []
    seen_rules: set[str] = set()
    for f in findings:
        for rule in pol.rules:
            if rule.id in seen_rules or not _matches(rule, plan, f, evidence):
                continue
            out.append((rule, f))
            seen_rules.add(rule.id)
            break
    return out[: pol.max_components]


def visualize(
    plan: Plan,
    evidence: Evidence,
    findings: list[Finding],
    factory: ComponentFactory,
    policy: Policy | None = None,
) -> tuple[list[Component], list[ComponentChoice]]:
    comps: list[Component] = []
    choices: list[ComponentChoice] = []
    for rule, f in select_rules(plan, evidence, findings, policy):
        comp = factory.build(rule, plan, f, evidence)
        if comp is None:
            continue
        comps.append(comp)
        choices.append(
            ComponentChoice(
                id=comp["id"],
                type=comp["type"],
                kind=comp.get("kind"),
                title=str(comp.get("title") or comp.get("label") or ""),
                reason=rule.reason,
                rule=rule.id,
            )
        )
    return comps, choices


def policy_table(policy: Policy | None = None) -> list[dict[str, Any]]:
    """Flat rows for documentation / reports."""
    return [
        {
            "rule": r.id,
            "intent": r.when.intent or "(cualquiera)",
            "finding": r.when.finding,
            "component": r.component.type + (f"/{r.component.kind}" if r.component.kind else ""),
            "condition": ", ".join(
                f"{k}={v}"
                for k, v in r.when.model_dump(exclude={"intent", "finding"}).items()
                if v is not None
            ),
        }
        for r in (policy or load_policy()).rules
    ]
