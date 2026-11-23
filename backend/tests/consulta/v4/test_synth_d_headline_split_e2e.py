"""Decisión del controller 2026-11-04 (ISSUE-074): in «¿cómo vamos?» a KPI card whose gap frente a plan has an unmapped-plan part
(Sub-CG «0», pequeñas cuentas) shows it on the SAME line, with the lens's own split (`GapSplit` of `build_cards`, the
function behind the page): «…; −5.372,28 k$ frente a plan (−7,27 %), de los que −5.072,19 k$ son plan sin mapear
(pequeñas cuentas); rendimiento −300,09 k$ · OK». The severity label is the lens's; with no unmapped part the line is as before."""

from __future__ import annotations

from app.lenses import build_page
from app.lenses.common import v
from tests.consulta.v4.e2e_support import ask, data_access, make_engine


def split_line(c) -> str:
    d, sp = c.vs_plan, c.vs_plan.split
    return (f"{c.kpi}: {v(c.value, c.unit)['display']}; {v(d.abs, d.unit)['display']} frente a plan "
            f"({v(d.pct, 'ratio')['display']}), de los que {v(sp.small_accounts, 'k$')['display']} son plan sin mapear "
            f"(pequeñas cuentas); rendimiento {v(sp.performance, 'k$')['display']} · {c.severity}")  # fmt: skip


def has_unmapped(c) -> bool:
    return c.vs_plan is not None and c.vs_plan.split is not None and v(c.vs_plan.split.small_accounts, "k$")["value"] != 0


def test_a_card_with_an_unmapped_plan_shows_the_split_on_the_same_line(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "¿cómo vamos?")
    cards = {c.kpi: c for c in build_page(eng.data.state, "cg-lead", {}).cards}
    lines = [ln.lstrip("- ") for ln in r.answer_md.splitlines() if ln.startswith("- ")]
    split_cards = [c for c in cards.values() if has_unmapped(c)]
    assert split_cards, "the synthetic close has small accounts: the test needs at least one split card"
    for c in split_cards:
        assert split_line(c) in lines, (split_line(c), lines)
    assert "sin mapear" in r.answer_md


def test_a_card_without_unmapped_plan_keeps_its_line(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "¿cómo vamos?")
    cards = {c.kpi: c for c in build_page(eng.data.state, "cg-lead", {}).cards}
    for ln in (x for x in r.answer_md.splitlines() if x.startswith("- ")):
        kpi = ln.lstrip("- ").split(":")[0]
        if not has_unmapped(cards[kpi]):
            assert "sin mapear" not in ln and "rendimiento" not in ln, ln
