"""Mi panel on the REAL Sep FY27 close: a pinned Consulta plan and a pinned lens filter re-render with the SAME figures
as the original answer / lens page, with no translator call (skips with a reason when ../sources is missing)."""

from __future__ import annotations

import json

import pytest

from app.api.filters import LENS_FILTERS
from app.lenses import build_page
from app.panel import service as SV
from app.panel.store import StoredCard
from tests.consulta.conftest import real_tools  # noqa: F401  (fixture)
from tests.consulta.v4.e2e_support import CLIENT, REV, REV_PLAN_ABS, ask, data_access, make_engine, q1, s
from tests.panel.conftest import SpyTranslator
from tests.panel.support import executed_plan

pytestmark = pytest.mark.data
OK = ("verified", "verified_with_assumption")

PLANS = {
    "top5 clientes por Revenue": q1(s("ranking", measures=[REV, REV_PLAN_ABS], group_by=[{"kind": "dim", "name": CLIENT}], limit=5, order={"by": REV, "dir": "desc"})),
    "revenue total": q1(s(measures=[REV])),
    "B2B total": q1(s(measures=[{"key": "B2B"}])),
}  # fmt: skip


def _card(kind, definition, source=None):
    return StoredCard("c1", "alice", kind, "t", 0, "2026-11-16T00:00:00", source or {}, definition)


@pytest.mark.parametrize("question", list(PLANS))
def test_a_pinned_consulta_plan_recomputes_to_the_figures_of_the_original_answer(real_tools, question):  # noqa: F811
    eng = make_engine(data_access(real_tools))
    original = ask(eng, question, PLANS[question])
    assert original.meta["outcome"] in OK, original.answer_md
    plan = executed_plan(original)
    spy = SpyTranslator()
    eng._translator = spy  # noqa: SLF001  from here on, any translator call fails the test
    card = _card("consulta", {"plan": plan, "presentation": {"format": "all"}, "question": question})
    r = SV.render_card(real_tools.state, eng, card)
    assert r.status == "ok", r.error
    shown = [c for c in original.components if c["type"] in SV.PIN_TYPES]
    assert json.dumps(r.components, sort_keys=True) == json.dumps(shown, sort_keys=True)
    assert r.how and r.how.tool_calls and r.how.perimeter and r.period
    assert spy.calls == []


def test_a_pinned_lens_filter_recomputes_to_the_figures_of_the_lens_page(real_tools):  # noqa: F811
    state = real_tools.state
    assert "sub_cg" in {sp.key for sp in LENS_FILTERS["cg-lead"]}
    lf = {"sub_cg": "LS"}
    page = build_page(state, "cg-lead", {}, None, lf)
    want = next(x for x in page.sections if x.kind == "headline")
    r = SV.render_card(state, None, _card("lens", {"lens": "cg-lead", "filters": {}, "lens_filters": lf, "section_id": want.id}, {"lens_label": "CG Lead"}))
    assert r.status == "ok" and r.lens, r.error
    assert json.dumps(r.lens["section"], sort_keys=True) == json.dumps(want.model_dump(mode="json"), sort_keys=True)
    assert [c["value"] for c in r.lens["cards"]] == [c.model_dump(mode="json")["value"] for c in page.cards]
    assert r.source_line == "Lente CG Lead · Sub-CG = LS"
    assert r.period


def test_a_responsable_block_card(real_tools):  # noqa: F811
    state = real_tools.state
    lf = {"block": "NS"}
    page = build_page(state, "responsable", {}, None, lf)
    sec = page.sections[0]
    r = SV.render_card(state, None, _card("lens", {"lens": "responsable", "filters": {}, "lens_filters": lf, "section_id": sec.id}, {"lens_label": "Responsable"}))
    assert r.status == "ok" and r.source_line == "Lente Responsable · Responsable = NS"
    assert json.dumps(r.lens["section"], sort_keys=True) == json.dumps(sec.model_dump(mode="json"), sort_keys=True)
