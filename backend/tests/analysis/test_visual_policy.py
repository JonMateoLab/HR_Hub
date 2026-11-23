"""Visual policy: intent / finding kind -> component, caps, trend rule, never a chart for one number.

TRACE: REQ FR-13; ADR-0007, ADR-0025
"""

from __future__ import annotations

import pytest

from app.analysis.contracts import Evidence, Finding, Plan
from app.analysis.visual_policy import Policy, load_policy, policy_table, select_rules, visualize


class FakeFactory:
    def build(self, rule, plan, finding, evidence):
        return {
            "id": f"c_{rule.id}",
            "type": rule.component.type,
            "kind": rule.component.kind,
            "title": rule.id,
        }


def F(kind, **data):
    return Finding(id="H1", kind=kind, facts=[], text_hint="", data=data)


def pick(intent, finding, periods=1):
    p = Plan(intent=intent)
    return [r.id for r, _ in select_rules(p, Evidence(periods=periods), [finding])]


@pytest.mark.parametrize(
    "intent,finding,expected",
    [
        ("puente_desviacion", F("gap_decomposition"), ["bridge-waterfall"]),
        ("ranking_desviacion", F("ranking", group_count=5), ["ranking-bar"]),
        ("ranking_desviacion", F("ranking", group_count=1), ["ranking-single-kpi"]),  # one group: a KPI card, never a chart
        ("comparacion", F("comparison", group_count=2), []),
        ("comparacion", F("comparison", group_count=3), ["compare-bar"]),
        ("comparacion", F("comparison", group_count=12), ["compare-bar"]),
        ("comparacion", F("comparison", group_count=13), ["compare-table"]),
        ("composicion", F("composition", group_count=4), ["composition-stacked"]),
        ("composicion", F("composition", group_count=1), []),
        ("valor", F("value", group_count=0), ["value-kpi"]),
        ("detalle", F("ranking", group_count=9), ["detail-table"]),
        ("alertas", F("alert_summary"), ["alerts-list"]),
        ("calidad", F("data_quality"), []),
        ("definicion", F("definition"), []),
    ],
)
def test_policy_table(intent, finding, expected):
    assert pick(intent, finding) == expected


def test_comparison_spread_finding_never_draws():
    assert pick("comparacion", F("comparison", group_count=5, role="spread")) == []


def test_trend_line_only_with_more_than_one_period():
    assert pick("valor", F("trend", points=[1, 2]), periods=1) == []
    assert pick("valor", F("trend", points=[1, 2]), periods=2) == ["trend-line"]


def test_max_two_components_and_one_per_rule():
    findings = [F("gap_decomposition"), F("ranking", group_count=5), F("trend"), F("value")]
    pol = Policy.model_validate(
        {
            "version": 1,
            "max_components": 2,
            "rules": [
                {
                    "id": "a",
                    "when": {"finding": "gap_decomposition"},
                    "component": {"type": "chart", "kind": "waterfall"},
                    "reason": "r",
                },
                {
                    "id": "b",
                    "when": {"finding": "ranking"},
                    "component": {"type": "chart", "kind": "bar"},
                    "reason": "r",
                },
                {"id": "c", "when": {"finding": "value"}, "component": {"type": "kpi"}, "reason": "r"},
            ],
        }
    )
    comps, choices = visualize(Plan(intent="valor"), Evidence(), findings, FakeFactory(), pol)
    assert [c["id"] for c in comps] == ["c_a", "c_b"] and len(choices) == 2
    assert choices[0].reason == "r" and choices[0].rule == "a"


def test_shipped_policy_is_capped_and_documented():
    pol = load_policy()
    assert pol.max_components <= 2 and all(r.reason for r in pol.rules)
    rows = policy_table()
    assert {"bridge-waterfall", "trend-line"} <= {r["rule"] for r in rows}
    # every chart rule demands at least 2 groups (or is a bridge / trend with its own guard)
    for r in pol.rules:
        if r.component.type == "chart" and r.component.kind in ("bar", "stacked_bar"):
            assert (r.when.min_groups or 0) >= 2
