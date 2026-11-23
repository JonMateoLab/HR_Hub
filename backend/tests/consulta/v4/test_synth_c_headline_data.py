"""The four headline KPIs of «¿cómo vamos?» equal the lens API's for the same perimeter (real close, `-m data`): the whole
close (cg-lead) and one Responsable block (decisión del controller 2026-11-04)."""

from __future__ import annotations

import pytest

from app.lenses import build_page
from app.lenses.common import v
from tests.consulta.v4.e2e_support import ask, data_access, make_engine

pytestmark = pytest.mark.data
OK = ("verified", "verified_with_assumption")


@pytest.fixture(scope="module")
def eng(real_tools):
    return make_engine(data_access(real_tools))


def _check(r, page):
    assert r.meta["outcome"] in OK and r.meta["path"] == "recognizer", r.answer_md
    assert "Asumo" not in r.answer_md
    lines = {ln.split(":")[0].lstrip("- "): ln for ln in r.answer_md.splitlines() if ln.startswith("- ")}
    assert set(lines) == {"Revenue", "Sales", "CCI%", "Missing Rev"}, r.answer_md
    for c in page.cards:
        ln = lines[c.kpi]
        assert v(c.value, c.unit)["display"] in ln and c.severity in ln, (c.kpi, ln)
        if c.vs_plan is not None and c.vs_plan.abs is not None:
            assert v(c.vs_plan.abs, c.vs_plan.unit or "k$")["display"] in ln, (c.kpi, ln)
        if c.vs_plan is not None and c.vs_plan.pct is not None:
            assert v(c.vs_plan.pct, "ratio")["display"] in ln, (c.kpi, ln)


def test_whole_close_equals_the_cg_lead_page(eng):
    n = len(eng.translator.calls)
    r = ask(eng, "¿cómo vamos?")
    assert len(eng.translator.calls) == n
    _check(r, build_page(eng.data.state, "cg-lead", {}))
    assert "todo el cierre" in r.answer_md


def test_one_block_equals_the_responsable_page_of_that_block(eng):
    r = ask(eng, "¿cómo va el bloque NS?")
    _check(r, build_page(eng.data.state, "responsable", {}, "NS"))
    assert "NS" in r.answer_md.splitlines()[0]


def test_the_cg_lead_context_gives_the_same_whole_close_answer(eng):
    r = ask(eng, "¿cómo vamos este mes?", lens="cg-lead")
    _check(r, build_page(eng.data.state, "cg-lead", {}))
