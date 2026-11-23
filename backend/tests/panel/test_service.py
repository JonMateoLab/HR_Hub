"""Recompute of a Mi panel card (SYNTHETIC close): same figures as the answer, no LLM, honest failure."""

from __future__ import annotations

import json

import pytest

from app.agents.consulta.v4.pipeline import PlanInvalid
from app.panel import service as SV
from app.panel.store import StoredCard
from tests.panel.support import answer, executed_plan

OK = ("verified", "verified_with_assumption")


def _card(kind: str, definition: dict, source: dict | None = None, title: str = "t") -> StoredCard:
    return StoredCard("c1", "alice", kind, title, 0, "2026-11-16T00:00:00", source or {}, definition)


def _consulta_card(plan: dict, question: str = "revenue por cliente") -> StoredCard:
    return _card(
        "consulta", {"plan": plan, "presentation": {"format": "all", "components": []}, "question": question}
    )


def _figures(components: list[dict]) -> str:
    return json.dumps(components, sort_keys=True, ensure_ascii=False)


def test_replay_gives_the_same_components_as_the_answer_and_never_calls_the_translator(engine, spy):
    res = answer(engine)
    assert res.meta["outcome"] in OK and res.components
    out = engine.replay(executed_plan(res))
    assert out.meta["outcome"] in OK
    assert _figures(out.components) == _figures(res.components)
    assert spy.calls == []


def test_render_consulta_card_is_ok_with_traceability(engine, synthetic_state, spy):
    res = answer(engine)
    r = SV.render_card(synthetic_state, engine, _consulta_card(executed_plan(res)))
    assert r.status == "ok" and r.error is None and r.components
    assert r.source_line == "De tu pregunta: «revenue por cliente»"
    assert r.period and r.how and r.how.understood and r.how.tool_calls
    assert r.how.rows and r.how.measures and r.how.perimeter
    assert spy.calls == []


def test_a_plan_that_no_longer_validates_is_an_honest_message_and_no_figures(engine, synthetic_state, spy):
    plan = executed_plan(answer(engine))
    plan["steps"][0]["measures"] = [{"key": "MedidaQueYaNoExiste"}]  # a catalog change
    with pytest.raises(PlanInvalid):
        engine.replay(plan)
    r = SV.render_card(synthetic_state, engine, _consulta_card(plan))
    assert r.status == "stale" and r.error and r.error.startswith("Esta tarjeta ya no se puede recalcular: ")
    assert r.components == [] and r.how is None
    assert spy.calls == []


def test_a_verifier_rejection_on_the_new_close_is_stale_not_figures(engine, synthetic_state, monkeypatch):
    plan = executed_plan(answer(engine))
    real = engine.replay

    def failing(p):
        res = real(p)
        res.meta["outcome"] = "failed"
        return res

    monkeypatch.setattr(engine, "replay", failing)
    r = SV.render_card(synthetic_state, engine, _consulta_card(plan))
    assert r.status == "stale" and "verificador" in (r.error or "") and r.components == []


def test_an_engine_crash_in_one_card_is_contained(engine, synthetic_state, monkeypatch):
    monkeypatch.setattr(engine, "replay", lambda p: (_ for _ in ()).throw(RuntimeError("boom")))
    r = SV.render_card(synthetic_state, engine, _consulta_card(executed_plan(answer(engine))))
    assert r.status == "stale" and "RuntimeError" in (r.error or "")


def test_lens_card_rebuilds_the_section_with_its_filters(synthetic_state):
    card = _card(
        "lens",
        {"lens": "cg-lead", "filters": {}, "lens_filters": {}, "section_id": None},
        {"lens_label": "CG Lead"},
    )
    r = SV.render_card(synthetic_state, None, card)
    assert r.status == "ok" and r.lens and r.lens["section"]["kind"] == "headline" and r.lens["cards"]
    assert r.source_line == "Lente CG Lead" and r.how and r.how.load_id


def test_lens_source_line_names_the_filters(synthetic_state):
    card = _card(
        "lens",
        {"lens": "cg-lead", "filters": {}, "lens_filters": {"sub_cg": "LS"}, "section_id": None},
        {"lens_label": "CG Lead"},
    )
    assert SV.source_line(card) == "Lente CG Lead · Sub-CG = LS"


def test_lens_card_with_a_filter_value_that_no_longer_exists_is_stale(synthetic_state):
    card = _card(
        "lens",
        {"lens": "cg-lead", "filters": {}, "lens_filters": {"sub_cg": "NO-EXISTE"}, "section_id": None},
    )
    r = SV.render_card(synthetic_state, None, card)
    assert (
        r.status == "stale"
        and r.error.startswith("Esta tarjeta ya no se puede recalcular: ")
        and r.lens is None
    )


def test_lens_card_with_a_missing_section_is_stale(synthetic_state):
    card = _card(
        "lens", {"lens": "cg-lead", "filters": {}, "lens_filters": {}, "section_id": "seccion-que-ya-no-esta"}
    )
    r = SV.render_card(synthetic_state, None, card)
    assert r.status == "stale" and "seccion-que-ya-no-esta" in (r.error or "")
