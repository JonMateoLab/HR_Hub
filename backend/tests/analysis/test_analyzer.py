"""Analyzer: variance decomposition identity, small-accounts split, shares, significance, reclass hook.

TRACE: ADR-0018 (amendment), K-074; ADR-0025
"""

from __future__ import annotations

from app.analysis.analyzer import analyze, is_small_accounts
from app.analysis.contracts import Plan
from tests.analysis.conftest import gathered, result


def _plan(**kw):
    return Plan(**kw)


def test_bridge_decomposes_gap_into_performance_and_small_accounts(bridge_result):
    g = gathered(_plan(intent="puente_desviacion", metrics=["Revenue"]), bridge_result)
    findings = analyze(g)
    facts = {f.id: f for f in g.book.facts}
    head = findings[0]
    assert head.kind == "gap_decomposition"
    by_label = {facts[i].label: facts[i].value for i in head.facts}
    assert by_label["Revenue B/(W) Plan · pequeñas cuentas"] == -70.0
    assert by_label["Revenue B/(W) Plan · rendimiento"] == -30.0
    assert by_label["Revenue B/(W) Plan · total"] == -100.0
    assert abs(-70.0 + -30.0 - -100.0) < 1e-9  # identity: gap = performance + small accounts
    steps = head.data["steps"]
    assert [s["role"] for s in steps] == ["start", "delta", "delta", "delta", "delta", "end"]
    assert steps[0]["label"] == "Plan" and steps[1]["label"] == "Pequeñas cuentas (sin cliente)"
    assert steps[-1]["label"] == "Real"
    # waterfall closes: plan + Σ deltas = actual
    vals = [facts[s["fact"]].value for s in steps]
    assert abs(vals[0] + sum(vals[1:-1]) - vals[-1]) < 1e-6


def test_drivers_exclude_small_accounts_and_carry_share_of_gap(bridge_result):
    g = gathered(_plan(intent="puente_desviacion", metrics=["Revenue"]), bridge_result)
    drivers = [f for f in analyze(g) if f.kind == "driver"]
    assert [d.data["label"] for d in drivers] == ["LS", "CGS", "TRV"]  # by |contribution|, no "0" bucket
    facts = {f.id: f for f in g.book.facts}
    ls = next(facts[i] for i in drivers[0].facts if i != drivers[0].data["fact"])
    assert ls.display == "50,00 %" and ls.unit == "%"  # -50 / -100
    assert "a favor" in drivers[1].text_hint and len(drivers[1].facts) == 1  # CGS offsets: no share


def test_bridge_without_small_accounts_bucket():
    res = result(
        ["Revenue", "Revenue Plan", "Revenue B/(W) Plan"],
        [("LS", {"Revenue": 50.0, "Revenue Plan": 100.0, "Revenue B/(W) Plan": -50.0})],
        {"Revenue": 50.0, "Revenue Plan": 100.0, "Revenue B/(W) Plan": -50.0},
    )
    g = gathered(_plan(intent="puente_desviacion", metrics=["Revenue"]), res)
    head = analyze(g)[0]
    assert "Sin bucket de pequeñas cuentas" in head.text_hint
    assert [s["label"] for s in head.data["steps"]] == ["Plan", "LS", "Real"]


def test_bridge_inconsistent_groups_are_flagged_not_hidden():
    res = result(
        ["Revenue", "Revenue Plan", "Revenue B/(W) Plan"],
        [("LS", {"Revenue": 50.0, "Revenue Plan": 100.0, "Revenue B/(W) Plan": -50.0})],
        {"Revenue": 50.0, "Revenue Plan": 100.0, "Revenue B/(W) Plan": -80.0},
    )
    f = analyze(gathered(_plan(intent="puente_desviacion", metrics=["Revenue"]), res))
    assert [x.kind for x in f] == ["inconsistency"]


def test_composition_shares_sum_to_one_hundred():
    rows = [("A", {"Missing Revenues": 60.0}), ("B", {"Missing Revenues": 30.0}),
            ("C", {"Missing Revenues": 6.0}), ("D", {"Missing Revenues": 4.0})]  # fmt: skip
    res = result(["Missing Revenues"], rows, {"Missing Revenues": 100.0}, group_by=("Service Group",))
    g = gathered(_plan(intent="composicion", metrics=["Missing Revenues"]), res)
    f = analyze(g)[0]
    assert f.kind == "composition" and f.data["shares"] is True
    shares = [x.value for x in g.book.facts if x.unit == "%"]
    assert shares == [60.0, 30.0, 6.0, 4.0]  # top 3 + resto
    assert sum(shares) == 100.0
    assert [x["label"] for x in f.data["groups"]] == ["A", "B", "C", "D"]


def test_composition_with_mixed_signs_refuses_shares():
    rows = [("A", {"Missing Revenues": 60.0}), ("B", {"Missing Revenues": -10.0})]
    res = result(["Missing Revenues"], rows, {"Missing Revenues": 50.0}, group_by=("Service Group",))
    f = analyze(gathered(_plan(intent="composicion", metrics=["Missing Revenues"]), res))[0]
    assert f.data["shares"] is False and "signos mixtos" in f.text_hint


def test_comparison_spread_in_pp_for_ratios():
    rows = [("A", {"CCI%": 0.40}), ("B", {"CCI%": 0.30}), ("C", {"CCI%": 0.10})]
    res = result(["CCI%"], rows, {"CCI%": 0.28}, units={"CCI%": "ratio"})
    g = gathered(_plan(intent="comparacion", metrics=["CCI%"]), res)
    findings = analyze(g)
    spread = next(f for f in findings if f.data.get("role") == "spread")
    assert "30,00 pp" in spread.text_hint
    assert findings[0].data["points"][0] == {"label": "A", "value": 0.4}


def test_ranking_orders_worst_first_and_flags_reclassification():
    rows = [("LS", {"Sales B/(W) Plan": -90.0}), ("RTL", {"Sales B/(W) Plan": -30.0})]
    res = result(["Sales B/(W) Plan"], rows, {"Sales B/(W) Plan": -120.0}, order="asc")
    g = gathered(_plan(intent="ranking_desviacion", metrics=["Sales B/(W) Plan"]), res)
    from app.analysis.analyzer import Analyzer

    f = Analyzer(g.book, lambda dim, lab: {"note": "reclasificado"} if lab == "RTL" else None).run(g)
    assert f[-1].kind == "ranking" and f[-1].text_hint.index("LS") < f[-1].text_hint.index("RTL")
    assert [x.kind for x in f].count("reclassification") == 1


def test_gilc_not_significant_flag():
    res = result(["Rev GILC%"], [], {"Rev GILC%": None}, group_by=(), units={"Rev GILC%": "ratio"})
    g = gathered(_plan(intent="valor", metrics=["Rev GILC%"]), res)
    f = analyze(g)
    assert [x.kind for x in f] == ["value", "significance"]
    assert g.book.facts[0].display == "no significativo" and g.book.facts[0].value is None


def test_small_accounts_labels_match_diagnostico():
    from app.agents.diagnostico.metrics import UNMAPPED_LABELS

    assert all(is_small_accounts(x) for x in UNMAPPED_LABELS) and not is_small_accounts("LS")
