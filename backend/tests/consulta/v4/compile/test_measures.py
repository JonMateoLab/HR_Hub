"""Measures, derived measures and the comparisons map -> base measures (design §5.1 step 1, §3.2); k$/k€ never mixed."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.compile.errors import CompileError
from app.agents.consulta.v4.compile.measures import evaluate_target, resolve_measure
from app.agents.consulta.v4.qpl import load_catalog
from app.agents.consulta.v4.qpl.schema import MeasureSpec, Vs

CAT = load_catalog()


def M(key, base=None, form=None, variant="estandar"):
    return MeasureSpec(key=key, variant=variant, vs=Vs(base=base, form=form) if base else None)


def test_plain_kpi_and_base_column():
    r = resolve_measure(M("CCI%"), CAT)
    assert r.unit == "ratio" and r.kind == "pct_ratio" and set(r.leaves) == {"Contract CI", "Revenue"}
    assert r.families == (("MMB", ("Contract CI", "Revenue")),) and not r.signed
    assert resolve_measure(M("Revenue"), CAT).display_unit == "k$"


@pytest.mark.parametrize(
    "key,base,form,target,unit",
    [
        ("Revenue", "plan", "abs", "Revenue B/(W) Plan", "k$"),
        ("Revenue", "plan", "pct", "Revenue vs Plan %", "ratio"),
        ("Revenue", "plan", "attainment", "Revenue Attainment", "ratio"),
        ("Revenue", "lfy", "abs", "Revenue B/(W) LFY", "k€"),
        ("Revenue", "lfy", "pct", "Rev GILC%", "ratio"),
        ("CCI%", "plan", "pp", "CCI% B/(W) Plan", "pp"),
        ("CCI%", "lfy", "pp", "CCI% B/(W) LFY", "pp"),
        ("B2B", "plan", "abs", "sub(B2B, B2B Plan)", "ratio"),
    ],
)
def test_comparisons_map_to_executable_targets(key, base, form, target, unit):
    r = resolve_measure(M(key, base, form), CAT)
    assert r.target == target and r.unit == unit and r.signed == (form != "attainment")


def test_bps_is_the_pp_figure_shown_in_pb():
    r = resolve_measure(M("CCI%", "plan", "bps"), CAT)
    assert r.target == "CCI% B/(W) Plan" and r.display_unit == "pb"


def test_combination_without_source_is_qv08_with_the_catalog_reason():
    with pytest.raises(CompileError) as e:
        resolve_measure(M("Missing Revenues", "plan", "abs"), CAT)
    assert e.value.code == "QV-08" and "plan ni año anterior" in e.value.message
    with pytest.raises(CompileError):
        resolve_measure(M("Revenue", "plan", "pp"), CAT)  # pp is not a form of an amount


def test_operations_variant_only_for_bw_plan():
    r = resolve_measure(M("Revenue B/(W) Plan", variant="operations"), CAT)
    assert r.target == "Revenue B/(W) Plan Operations"
    with pytest.raises(CompileError):
        resolve_measure(M("Revenue", variant="operations"), CAT)
    assert (
        resolve_measure(M("Revenue", "plan", "abs", "operations"), CAT).target
        == "Revenue B/(W) Plan Operations"
    )


def test_unknown_measure():
    with pytest.raises(CompileError) as e:
        resolve_measure(M("Nope"), CAT)
    assert e.value.code == "QV-02"


def test_derived_leaves_expand_and_split_by_row_type():
    r = resolve_measure(M("Backlog Months"), CAT)
    assert set(r.leaves) == {"Current FY Backlog", "Revenue"} and r.kind == "multiple" and r.unit == "months"
    assert r.display_unit == "meses" and r.bases == ("Revenue",)
    mr = resolve_measure(M("CCI% (incl. Missing Rev)"), CAT)
    assert {rt for rt, _ in mr.families} == {"MMB", "Missing Revenues"}  # K-060: one request per row type


def test_gilc_has_its_own_gate_not_the_min_base():
    r = resolve_measure(M("Rev GILC%"), CAT)
    assert r.gilc_py == "Revenue Prior Year" and r.bases == ()
    assert resolve_measure(M("CCI%"), CAT).bases == ("Revenue",)
    assert resolve_measure(M("Revenue", "plan", "pct"), CAT).bases == ("Revenue Plan",)


def test_evaluation_on_group_sums_den_zero_is_zero_with_ns():
    sums = {"Revenue B/(W) Plan": 5.0, "Revenue Plan": 0.0, "Revenue": 10.0, "Contract CI": 2.0}
    assert evaluate_target("Revenue vs Plan %", sums, CAT) == (0.0, True)  # Excel guard + n/s
    assert evaluate_target("Revenue vs Plan %", {**sums, "Revenue Plan": 50.0}, CAT) == (0.1, False)
    assert evaluate_target("CCI%", sums, CAT) == (0.2, False)
    assert evaluate_target(
        "sub(B2B, B2B Plan)", {"Sales": 8.0, "Revenue": 10.0, "Sales Plan": 6.0, "Revenue Plan": 10.0}, CAT
    )[0] == pytest.approx(0.2)
    v, ns = evaluate_target(
        "Backlog after Next FY",
        {"Total Backlog": 100.0, "Current FY Backlog": 60.0, "Next FY Backlog": 30.0},
        CAT,
    )
    assert v == pytest.approx(10.0) and not ns
    assert (
        evaluate_target("Rev GILC% (Missing Rev incl)", {"Revenue": 0.0, "Revenue Prior Year": 5.0}, CAT)[0]
        is None
    )  # #DIV/0!


def test_residue_of_cancelling_sums_is_snapped_to_zero():
    assert evaluate_target("Revenue", {"Revenue": 3e-13}, CAT) == (0.0, False)


def _currency(col):
    return CAT.units.get(col)  # the semantic layer's unit of the Book1 column (what the SQL guardrail checks)


def test_k_dollar_and_k_euro_are_never_mixed_in_an_amount():
    """For every measure x comparison of the catalog: an amount-unit target reads columns of ONE currency (a ratio may
    divide k$ by k$ and k€ by k€, CCI% B/(W) LFY subtracts two RATIOS: no money of two currencies is ever added)."""
    for key, bases in CAT.sections.comparisons.items():
        for base, forms in bases.items():
            for form in forms:
                r = resolve_measure(M(key, base, form), CAT)
                if r.unit in ("k$", "k€"):
                    cur = {_currency(c) for c in r.leaves}
                    assert cur == {r.unit}, (key, base, form, r.target, cur)
                assert r.unit == CAT.effective_unit(key, (base, form))
    for key in CAT.units:
        if CAT.units[key] in ("k$", "k€") and CAT.measure_row_types(key):
            r = resolve_measure(M(key), CAT)
            assert {_currency(c) for c in r.leaves} == {r.unit}, key


def test_lfy_absolute_is_k_euro_and_plan_absolute_is_k_dollar():
    assert resolve_measure(M("Revenue", "lfy", "abs"), CAT).unit == "k€"
    assert resolve_measure(M("Revenue", "plan", "abs"), CAT).unit == "k$"


def test_b2b_delta_is_in_x_like_its_level_and_a_pct_of_a_multiple_is_a_percentage():
    """H5-2: a delta of two multiples (0,47x - 0,45x) is +0,02x, never «2,00 %». Level and delta share the unit."""
    assert resolve_measure(M("B2B"), CAT).display_unit == "x"
    assert resolve_measure(M("B2B", "plan", "abs"), CAT).display_unit == "x"
    assert resolve_measure(M("CCI%", "plan", "pp"), CAT).display_unit == "pp"  # a pp delta of a % is not an x
    assert resolve_measure(M("Revenue", "plan", "pct"), CAT).display_unit == "%"


def test_b2b_delta_text_is_the_plain_number():
    from app.agents.consulta.v4.execute.model import Cell
    from app.agents.consulta.v4.outputs.base import format_cell

    m = resolve_measure(M("B2B", "plan", "abs"), CAT)
    shown, unit, text = format_cell(m, Cell(0.02))
    assert (shown, unit) == (0.02, "x") and text == "+0,02" and "%" not in text  # a number: no «%», no «x» (ISSUE-181)


@pytest.mark.parametrize("key", ["Rev GILC%", "Sales GILC%", "Rev GILC% (Missing Rev incl)"])
def test_every_gilc_has_the_py_base_gate(key):
    """H5-3: `Rev GILC% (Missing Rev incl)` had NO gate (a 3 k€ PY base printed a growth)."""
    assert resolve_measure(M(key), CAT).gilc_py == (
        "Sales Prior Year" if key.startswith("Sales") else "Revenue Prior Year"
    )


def test_mr_incl_gilc_on_a_tiny_py_is_n_s_like_rev_gilc():
    from app.agents.consulta.v4.execute.postops import Params, make_cell

    p = Params(50.0, 1.0, 50.0)
    sums = {"Revenue": 10.0, "Missing Revenues": 1.0, "Revenue Restated": 9.0, "Revenue Prior Year": 3.0}
    for key in ("Rev GILC%", "Rev GILC% (Missing Rev incl)"):
        m = resolve_measure(M(key), CAT)
        v, ns = evaluate_target(m.target, sums, CAT)
        cell = make_cell(m, v, ns, sums, p)
        assert cell.ns and "base PY" in (cell.reason or ""), key


@pytest.mark.parametrize("key", ["Rev GILC%", "Sales GILC%", "Rev GILC% (Missing Rev incl)"])
def test_gilc_with_py_zero_is_undefined_never_a_clean_zero(key):
    sums = {
        "Revenue": 10.0,
        "Revenue Restated": 5.0,
        "Sales Restated": 5.0,
        "Revenue Prior Year": 0.0,
        "Sales Prior Year": 0.0,
    }
    assert evaluate_target(key, sums, CAT) == (None, True)
