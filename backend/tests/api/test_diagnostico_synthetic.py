"""SYNTHETIC unit tests of the Diagnóstico agent on hand-built ViewNode trees (invented numbers).

TRACE: REQ FR-09 (TDS §6); 06-EVALUATION §1; NFR-08 (rule = YAML entry)
"""

from __future__ import annotations

import pytest

from app.agents.diagnostico.engine import EvalContext, encode_path, evaluate_tree, fmt_num, severity_for
from app.agents.diagnostico.metrics import METRICS
from app.agents.diagnostico.rules import load_rulebook, parse_rulebook
from app.engine.kpis import compute_kpis
from app.engine.views import ViewNode

KEYS = ["Revenue", "Contract CI", "CCI%", "Sales", "Revenue B/(W) Plan", "Sales B/(W) Plan", "CCI% B/(W) Plan",
        "CCI% B/(W) LFY", "Missing Revenues"]  # fmt: skip


def node(path, rev, plan, sales=0.0, sales_plan=0.0, cci=0.0, cci_plan=0.0, mr=0.0, children=()):
    sums = {"Revenue": rev, "Revenue Plan": plan, "Revenue B/(W) Plan": rev - plan, "Sales": sales,
            "Sales B/(W) Plan": sales - sales_plan, "Contract CI": cci, "Contract CI Plan": cci_plan,
            "Missing Revenues": mr}  # fmt: skip
    return ViewNode(
        path=path,
        label=path[-1] if path else None,
        level=len(path),
        kpis=compute_kpis(sums, KEYS),
        sums=sums,
        children=list(children),
    )


def tree():
    kids = [
        node(("A",), 700, 1500),
        node(("B",), 280, 300),
        node(("C",), 100, 100),
        node(("0",), 20, 400, sales=5, sales_plan=900),
    ]
    # parent sums = sum of children (invariant), kpis recomputed from the sums
    sums = {k: sum(c.sums[k] for c in kids) for k in kids[0].sums}
    return ViewNode((), None, 0, compute_kpis(sums, KEYS), sums, kids)


def ctx(levels=("summary", "sub_cg")):
    return EvalContext(lens="t", levels=list(levels), path_fn=lambda n: encode_path(n.path), explore_view="t")


BOOK = load_rulebook()


def by_rule(alerts):
    return {(a.level, a.path, a.rule.split(" ")[0]): a for a in alerts}


def test_rulebook_is_provisional_and_every_metric_registered():
    assert BOOK.status == "provisional"
    assert all(r.status == "provisional" for r in BOOK.rules)
    assert all(r.metric in METRICS for r in BOOK.rules)
    d5 = {r.id: r.threshold for r in BOOK.rules}
    assert d5["rev-vs-plan"].lt == -0.05 and d5["cci-vs-plan"].lt == -0.02 and d5["sales-vs-plan"].lt == -0.25
    assert d5["missing-rev"].gt == 100 and d5["unmapped"].gt == 0  # PRD §15 D5
    assert not next(r for r in BOOK.rules if r.id == "cci-vs-lfy").enabled  # D5 gives no LFY threshold


def test_new_rule_is_yaml_only():
    raw = {
        "version": 1, "status": "provisional",
        "rules": [{"id": "x", "name": "Rev -1 %", "metric": "rev_bw_plan_pct", "levels": ["summary"],
                   "threshold": {"lt": -0.01}, "action_template": "mira {top1}"}],
        "coherence": {"id": "c", "name": "c", "tolerance": 0.05, "action_template": "-"},
        "reconciliation": {"id": "r", "name": "r", "target": 0.98, "action_template": "-"},
    }  # fmt: skip
    alerts = evaluate_tree(tree(), parse_rulebook(raw), ctx())
    assert [a.level for a in alerts] == ["summary"] and alerts[
        0
    ].action == "mira A"  # the 0 bucket is never the owner


def test_revenue_rule_fires_with_top3_causes_and_k_threshold():
    alerts = evaluate_tree(tree(), BOOK, ctx())
    a = by_rule(alerts)[("summary", "total", "Revenue")]
    # performance perimeter = without the "0" bucket: 1080 rev vs 1900 plan (F-01)
    assert a.unit == "k$" and a.value == pytest.approx(1080 - 1900)
    assert (
        a.threshold == pytest.approx(-0.05 * 1900) and a.gap_abs == a.value
    )  # deviation vs plan, not the excess over the threshold
    assert [c.label for c in a.contributors] == ["A", "B"]  # most adverse first; never the 0 bucket
    assert a.severity == "ALERTA" and a.drill_link.startswith("/explore/t")
    assert "Pequeñas cuentas" not in a.action and a.provisional is True
    # identity: total gap = performance + small accounts (1100-1700... here -1200 = -820 + -380)
    assert a.split.total == pytest.approx(-1200) and a.split.performance == pytest.approx(-820)
    assert a.split.small_accounts == pytest.approx(-380)
    assert a.split.performance + a.split.small_accounts == pytest.approx(a.split.total)


def test_min_abs_and_unmapped_suppression():
    alerts = evaluate_tree(tree(), BOOK, ctx())
    paths = {(a.path, a.rule.split(" ")[0]) for a in alerts}
    assert ("B", "Revenue") not in paths  # -20 k$ < min_abs 500
    assert ("0", "Revenue") not in paths and ("0", "Sales") not in paths  # suppressed on the unmapped node
    assert ("0", "Plan") in paths  # ...and covered by the unmapped rule
    unmapped = next(a for a in alerts if a.rule.startswith("Plan de pequeñas cuentas"))
    assert unmapped.value == pytest.approx(900) and unmapped.severity == "REVISAR"


def test_levels_restrict_where_rules_run():
    only_summary = evaluate_tree(tree(), BOOK, ctx(levels=("summary",)))
    assert {a.level for a in only_summary} == {"summary"}


def test_severity_bands_and_direction():
    rule = next(r for r in BOOK.rules if r.id == "rev-vs-plan")
    assert severity_for(rule, -0.07) == "REVISAR" and severity_for(rule, -0.12) == "ALERTA"
    mr = next(r for r in BOOK.rules if r.id == "missing-rev")
    assert severity_for(mr, 300) == "REVISAR" and severity_for(mr, 600) == "ALERTA"


def test_deterministic():
    assert evaluate_tree(tree(), BOOK, ctx()) == evaluate_tree(tree(), BOOK, ctx())


def test_healthy_tree_has_no_alerts():
    kids = [node(("A",), 1000, 990, sales=500, sales_plan=490, cci=300, cci_plan=290)]
    root = ViewNode((), None, 0, kids[0].kpis, kids[0].sums, kids)
    assert evaluate_tree(root, BOOK, ctx()) == []


def test_number_format_is_es_es():
    assert fmt_num(-5372.28) == "−5.372" and fmt_num(1253.6, 1) == "1.253,6"
