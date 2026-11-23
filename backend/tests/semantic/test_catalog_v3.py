"""v3 sections of semantic_layer.yaml (design §3.2): they load, they only refer to what exists, formulas are unit
checked at load, and nothing in the file is a figure. `-m data` proves every reference against the real Book1."""

from __future__ import annotations

import re
from pathlib import Path

import pandas as pd
import pytest
import yaml

from app.agents.consulta.semantic import load_semantic_layer
from app.agents.consulta.v4.qpl import load_catalog
from app.paths import CONFIG_DIR
from app.semantic import expr as X
from app.semantic.catalog_v3 import block_sub_inds, load_v3_sections
from app.semantic.errors import SemanticError

RAW = CONFIG_DIR / "semantic_layer.yaml"


def _load_with(tmp_path: Path, patch) -> object:
    d = yaml.safe_load(RAW.read_text(encoding="utf-8"))
    patch(d)
    p = tmp_path / "semantic_layer.yaml"
    p.write_text(yaml.safe_dump(d, allow_unicode=True), encoding="utf-8")
    load_v3_sections.cache_clear()
    try:
        return load_v3_sections(p)
    finally:
        load_v3_sections.cache_clear()


def test_sections_load_and_v2_still_reads_the_file():
    s = load_v3_sections()
    assert {"amount", "pct_ratio", "multiple"} == set(s.measure_kinds)
    assert {d.key for d in s.derived_measures} >= {"Backlog Months", "B2B Plan", "Revenue vs Plan %"}
    assert set(s.named_sets) >= {
        "small_accounts",
        "not_assigned",
        "top_client",
        "mid_market",
        "responsable_block",
    }
    assert set(s.measure_axes) == {"backlog_trimestre", "backlog_horizonte"}
    assert load_semantic_layer().kpis  # the v2 loader is untouched by the new keys


def test_every_design_example_name_is_in_the_catalog():
    cat = load_catalog()
    for k in (
        "Revenue",
        "CCI%",
        "B2B",
        "Backlog Months",
        "Current FY Backlog",
        "Total Backlog",
        "Contract CI B/(W) Plan",
    ):
        assert cat.has_measure(k), k
    assert cat.comparison_target("Revenue", "plan", "pct") == "Revenue vs Plan %"
    assert cat.comparison_target("CCI%", "plan", "bps") == cat.comparison_target("CCI%", "plan", "pp")
    assert cat.comparison_target("Total Backlog", "plan", "abs") is None
    assert cat.comparison_no_source("Missing Revenues")
    assert cat.measure_kind("B2B") == "multiple" and cat.measure_kind("Backlog Months") == "multiple"
    assert cat.measure_kind("CCI%") == "pct_ratio" and cat.measure_kind("Revenue") == "amount"


def test_units_of_the_comparison_targets_are_known_and_never_mixed():
    cat = load_catalog()
    assert cat.effective_unit("Revenue", ("lfy", "abs")) == "k€"  # K-030
    assert cat.effective_unit("Revenue", ("plan", "abs")) == "k$"
    assert cat.effective_unit("Revenue", ("plan", "pct")) == "ratio"
    assert cat.effective_unit("B2B", ("plan", "abs")) == "ratio"  # sub(B2B, B2B Plan)
    assert cat.effective_unit("Backlog Months") == "months"


def test_responsable_block_members_and_sub_inds_come_from_the_lenses():
    lens = yaml.safe_load((CONFIG_DIR / "lenses.yaml").read_text(encoding="utf-8"))["lenses"]["responsable"]
    ns = load_v3_sections().named_sets["responsable_block"]
    assert set(ns.members) == set(lens["block_order"]) == {p["label"] for p in lens["parts"]}
    sub = block_sub_inds(ns.members)
    assert all(sub[m] for m in ns.members)
    assert set(dict(load_catalog().sets["responsable_block"].sub_inds)) == set(ns.members)


def test_no_figures_in_the_v3_sections():
    d = yaml.safe_load(RAW.read_text(encoding="utf-8"))
    sections = ["measure_kinds", "derived_measures", "comparisons", "named_sets", "measure_axes", "populations", "ambiguities", "lexicon_extras"]  # fmt: skip
    text = yaml.safe_dump({k: d[k] for k in sections}, allow_unicode=True)
    # only thresholds of the policy (a fraction / a pick index) may be numeric: no amounts, no k$ / k€ values
    nums = re.findall(r"(?<![\w.,])\d{3,}(?:[.,]\d+)?(?![\w.])", text)
    assert nums == [], nums


# ---- the loader refuses what is wrong, at start-up
def test_derived_formula_mixing_k_dollar_and_k_euro_fails_the_load(tmp_path):
    def p(d):
        d["derived_measures"].append(
            {"key": "Bad", "kind": "amount", "unit": "k$", "expr": "sub(Revenue, Revenue Restated)"}
        )

    with pytest.raises(SemanticError, match="mixes units"):
        _load_with(tmp_path, p)


def test_derived_div_of_k_dollar_by_k_euro_fails_the_load(tmp_path):
    def p(d):
        d["derived_measures"].append(
            {"key": "Bad", "kind": "pct_ratio", "unit": "ratio", "expr": "div(Revenue, Revenue Prior Year)"}
        )

    with pytest.raises(SemanticError, match="div mixes"):
        _load_with(tmp_path, p)


def test_derived_wrong_declared_unit_fails_the_load(tmp_path):
    def p(d):
        d["derived_measures"].append(
            {"key": "Bad", "kind": "amount", "unit": "k€", "expr": "sub(Revenue, Revenue Plan)"}
        )

    with pytest.raises(SemanticError, match="has unit k\\$ but declares k€"):
        _load_with(tmp_path, p)


@pytest.mark.parametrize(
    "mutate,msg",
    [
        (
            lambda d: d["derived_measures"].append(
                {"key": "X", "kind": "amount", "unit": "k$", "expr": "sub(Nope, Revenue)"}
            ),
            "unknown measure",
        ),
        (
            lambda d: d["derived_measures"].append(
                {"key": "X", "kind": "amount", "unit": "k$", "expr": "sub(Revenue"}
            ),
            "unclosed|unexpected",
        ),
        (
            lambda d: d["derived_measures"].append(
                {"key": "Revenue", "kind": "amount", "unit": "k$", "expr": "sub(Revenue, Revenue Plan)"}
            ),
            "redefine",
        ),
        (
            lambda d: d["derived_measures"].extend(
                [
                    {"key": "A", "kind": "amount", "unit": "k$", "expr": "sub(B, Revenue)"},
                    {"key": "B", "kind": "amount", "unit": "k$", "expr": "sub(A, Revenue)"},
                ]
            ),
            "cycle",
        ),  # fmt: skip
        (lambda d: d["comparisons"]["Revenue"]["plan"].update({"abs": "Does Not Exist"}), "comparisons"),
        (lambda d: d["comparisons"]["Revenue"]["plan"].update({"pp": "Revenue B/(W) Plan"}), "not admitted"),
        (lambda d: d["comparisons"]["Revenue"].update({"yoy": {"abs": "Revenue B/(W) LFY"}}), "base"),
        (lambda d: d["comparisons"].update({"Ghost": {}}), "unknown measure"),
        (lambda d: d["comparisons"]["no_source_reasons"].update({"B2B Plan": "x"}), "no_source_reasons"),
        (lambda d: d["named_sets"].update({"x": {"dim": "Nope", "values": ["a"]}}), "unknown dimension"),
        (
            lambda d: d["measure_axes"]["backlog_trimestre"]["members"].update({"Q9": "Nope"}),
            "unknown measure",
        ),
        (lambda d: d["measure_axes"]["backlog_trimestre"].update({"unit": "k€"}), "axis is"),
        (lambda d: d["populations"].update({"x": {"axis": {"kind": "dim", "name": "Nope"}}}), "bad axis"),
        (lambda d: d["populations"]["mm_clusters"].update({"requires": "nope"}), "unknown named set"),
        (lambda d: d["ambiguities"][0]["readings"].append({"dim": "Nope"}), "unknown dimension"),
        (lambda d: d["ambiguities"].append(dict(d["ambiguities"][0])), "duplicate"),
        (lambda d: d["measure_kinds"]["amount"].update({"bogus": 1}), "Extra inputs"),
    ],
)
def test_loader_rejects_dangling_references(tmp_path, mutate, msg):
    with pytest.raises((SemanticError, ValueError), match=msg):
        _load_with(tmp_path, mutate)


# ---- expression language
def units(name):
    return {"A": "k$", "B": "k$", "C": "k€", "R": "ratio"}.get(name)


def val(sums):
    return lambda n: sums[n]


def test_expr_parse_leaves_with_parens_and_nesting():
    n = X.parse("div(Revenue B/(W) Plan, sub(Revenue Plan, CCI% (incl. Missing Rev)))")
    assert X.leaves(n) == ["Revenue B/(W) Plan", "Revenue Plan", "CCI% (incl. Missing Rev)"]


def test_expr_evaluate_excel_guard_and_flag():
    n = X.parse("div(A, B)")
    assert X.evaluate(n, val({"A": 6, "B": 3})) == (2.0, False)
    assert X.evaluate(n, val({"A": 6, "B": 0})) == (0.0, True)  # den = 0 -> 0 + not significant
    assert X.evaluate(X.parse("sum(A, const(2), B)"), val({"A": 1, "B": 3})) == (6.0, False)
    assert X.evaluate(X.parse("sub(div(A, B), R)"), val({"A": 1, "B": 0, "R": 0.5})) == (-0.5, True)


@pytest.mark.parametrize(
    "text,declared,ok",
    [
        ("sub(A, B)", "k$", True),
        ("sub(A, C)", None, False),
        ("sum(A, C)", None, False),
        ("div(A, B)", "ratio", True),
        ("div(A, B)", "months", True),
        ("div(A, C)", "ratio", False),
        ("div(R, R)", "ratio", True),
        ("div(A, R)", None, False),
        ("sub(A, const(1))", "k$", True),
        ("div(A, B)", "k$", False),
    ],
)
def test_expr_unit_check(text, declared, ok):
    if ok:
        X.check_unit(text, units, declared)
    else:
        with pytest.raises(X.ExprError):
            X.check_unit(text, units, declared)


@pytest.mark.parametrize(
    "bad", ["", "div(A)", "sub(A, B, A)", "div(A, )", "sum(A)", "foo(A, B", "const(x)", "sub(A, B) junk"]
)
def test_expr_rejects_malformed(bad):
    with pytest.raises(X.ExprError):
        X.parse(bad)


def test_backlog_months_expands_to_base_columns():
    assert load_catalog().leaves("Backlog Months") == ["Current FY Backlog", "Revenue"]
    assert load_catalog().leaves("CCI%") == ["Contract CI", "Revenue"]


# ---- references against Book1 (shared by the unit lane on a synthetic frame and the real data lane)
def reference_problems(fact: pd.DataFrame, check_values: bool = True) -> list[str]:
    cat = load_catalog()
    s = load_v3_sections()
    cols = set(fact.columns)
    out: list[str] = []

    def values(dim):
        return {str(v) for v in fact[dim].dropna().unique()} if dim in cols else set()

    for key in cat.units:
        for c in cat.leaves(key):
            if (
                c not in cols and c != "Portfolio count"
            ):  # the view engine's pseudo-measure, not a Book1 column
                out.append(f"measure {key}: column {c!r} not in Book1")
    for name, a in s.measure_axes.items():
        for lab, col in a.members.items():
            for c in cat.leaves(col):
                if c not in cols:
                    out.append(f"axis {name}[{lab}]: column {c!r} not in Book1")
    for name, ns in s.named_sets.items():
        if ns.from_lenses:
            if check_values:
                for m, subs in cat.sets[name].sub_inds:
                    out += [
                        f"set {name}/{m}: Sub-Ind {v!r} not in Book1"
                        for v in subs
                        if v not in values("Sub-Ind")
                    ]
        else:
            if ns.dim not in cols:
                out.append(f"set {name}: dimension {ns.dim!r} not in Book1")
            elif check_values:
                out += [
                    f"set {name}: {v!r} not a value of {ns.dim}" for v in ns.values if v not in values(ns.dim)
                ]
    for pname, p in s.populations.items():
        if p.axis and p.axis["kind"] == "dim" and p.axis["name"] not in cols:
            out.append(f"population {pname}: {p.axis['name']!r} not in Book1")
    for a in s.ambiguities:
        for r in a.readings:
            if "dim" in r and r["dim"] not in cols:
                out.append(f"ambiguity {a.id}: dimension {r['dim']!r} not in Book1")
            elif "dim" in r and "value" in r and check_values and str(r["value"]) not in values(r["dim"]):
                out.append(f"ambiguity {a.id}: {r['value']!r} not a value of {r['dim']}")
    return out


def test_reference_check_detects_a_missing_column_and_value():
    fact = pd.DataFrame({"Sub-CG": ["0"], "Revenue": [1.0]})
    problems = reference_problems(fact, check_values=False)
    assert any("Segment" in p for p in problems)  # mid_market's dimension is absent from this frame
    assert any("column 'Contract CI' not in Book1" in p for p in problems)
    assert reference_problems(pd.DataFrame({"Sub-CG": ["x"]}))  # and values are checked too


@pytest.mark.data
def test_every_v3_reference_exists_in_the_real_book1(real_load):
    """Every measure column, dimension, named-set value, block Sub-Ind and ambiguity reading the v3 catalog names exists."""
    assert reference_problems(real_load.fact) == []
