"""Decision of the controller (2026-11-05): `comparar` shows, for EACH side, actual, the plan (or last-year) value and the deviation.
Synthetic close: LS Revenue 800 / plan 1000, I&S 500 / 450; last year (Prior Year) 720 / 450 k€."""

from __future__ import annotations

from app.agents.consulta.v4.answer.render import render_answer  # noqa: F401  (the rendered text is what the user reads)
from tests.consulta.v4.e2e_support import VS
from tests.consulta.v4.exec_support import answer, flt, query, step
from tests.consulta.v4.outputs.test_outputs import REPO, REV, REV_PLAN, REV_PLAN_PCT

SIDES = {"perimeters": [flt("Sub-CG", "LS"), flt("Sub-CG", "I&S")], "winner": "none"}


def _lines(ms):
    od, _ = answer(REPO, query(step(output="comparar", measures=ms, sides=SIDES)))
    f = {x.id: x.display for x in od.facts}
    out = []
    for s in od.body:
        text = {k: f.get(v, od.labels.get(v, v)) for k, v in s.slots.items()}
        out.append((s.template, text))
    return out


def test_each_side_shows_actual_plan_and_both_deviations():
    ref = {t["lado"]: t for tpl, t in _lines([REV, REV_PLAN, REV_PLAN_PCT]) if tpl == "comparar.ref.plan_abs_pct"}
    assert ref["Sub-CG = LS"]["F_valor"] == "800,00 k$" and ref["Sub-CG = LS"]["F_base"] == "1.000,00 k$", ref
    assert (ref["Sub-CG = LS"]["F_vs"], ref["Sub-CG = LS"]["F_pct"]) == ("−200,00 k$", "−20,00 %"), ref
    assert (ref["Sub-CG = I&S"]["F_valor"], ref["Sub-CG = I&S"]["F_base"], ref["Sub-CG = I&S"]["F_vs"]) == ("500,00 k$", "450,00 k$", "+50,00 k$"), ref


def test_the_deviation_alone_still_shows_actual_and_plan_per_side():
    ref = {t["lado"]: t for tpl, t in _lines([REV_PLAN]) if tpl == "comparar.ref.plan_abs"}
    assert (ref["Sub-CG = LS"]["F_valor"], ref["Sub-CG = LS"]["F_base"], ref["Sub-CG = LS"]["F_vs"]) == ("800,00 k$", "1.000,00 k$", "−200,00 k$"), ref


def test_last_year_per_side_is_in_k_eur():
    ref = {t["lado"]: t for tpl, t in _lines([REV, {"key": "Revenue", "vs": VS("lfy", "abs")}]) if tpl == "comparar.ref.lfy_abs"}
    assert ref["Sub-CG = LS"]["F_base"] == "720,00 k€" and ref["Sub-CG = I&S"]["F_base"] == "450,00 k€", ref


def test_a_plain_comparison_has_no_reference():
    assert not [t for t, _ in _lines([REV]) if t.startswith("comparar.ref")]


def test_the_operations_variant_has_no_reference():
    ops = {"key": "Revenue", "variant": "operations", "vs": VS("plan", "abs")}
    assert not [t for t, _ in _lines([REV, ops]) if t.startswith("comparar.ref")]
