"""controller 2026-11-05 (ISSUE-135): «¿por qué?» / «¿es normal?» right after a META answer (the alerts list, the reconciliation, the
owners of several items) ASKS «¿Por qué de cuál?», the items shown as options (each alert; each sheet BELOW the gate). Picking one
explains it: an alert -> its bridge / drivers (or, where the rule has none, the rule behind it); a sheet -> its explained
differences. Options come from the engine; the translator is never called. SYNTHETIC close and report."""

from __future__ import annotations

import json

import pytest

from tests.consulta.v4.e2e_support import ask, data_access, make_engine

OK = ("verified", "verified_with_assumption")
WHY = ["¿por qué?", "¿y por qué?", "por qué", "¿por qué pasa eso?", "¿es normal?", "¿eso es normal?", "¿esto es normal?", "¿y es normal?"]


def _report(load_id: str) -> dict:
    def sheet(name, cmp_, ok, diffs):
        return {"sheet": name, "cells_compared": cmp_, "cells_matched": ok, "pct": 100.0 * ok / cmp_, "meets_target": ok / cmp_ >= 0.98, "diffs": diffs}

    def diffs(sh, n):
        return [{"sheet": sh, "path": [sh, f"G{i}"], "column": "Sales", "sheet_value": 10.0, "engine_value": 11.0, "delta": 1.0,
                 "class": "reclassification", "note": "", "row_kind": "group", "view": sh.lower(), "kpi": "Sales"} for i in range(n)]

    return {
        "load": {"load_id": load_id, "period": {"month": "Sep", "quarter": "Q1"}, "rows": 1}, "reference": "PRD synthetic.xlsx", "target_pct": 98.0,
        "total": {"cells_compared": 3150, "cells_matched": 3000, "pct": 95.0},
        "sheets": [
            sheet("Summary", 150, 150, []),
            sheet("MM", 1000, 900, diffs("MM", 100)),
            sheet("Cluster", 2000, 1900, diffs("Cluster", 100)),
        ],
    }


@pytest.fixture
def eng(tools):
    d = data_access(tools)
    d.state.reports_dir.mkdir(parents=True, exist_ok=True)
    (d.state.reports_dir / "reconciliation.json").write_text(json.dumps(_report(d.state.current().load_id)), encoding="utf-8")
    return make_engine(d)


def _asked_which(r) -> bool:
    return r.meta["outcome"] == "clarify" and r.answer_md.splitlines()[0].strip() == "¿Por qué de cuál?"


def _labels(r):
    return [o["label"] for o in r.meta["clarify_options"]]


# ------------------------------------------------------------------ reconciliation
@pytest.mark.parametrize("why", WHY)
def test_why_after_the_reconciliation_asks_which_sheet_below_the_gate(eng, why):
    r1 = ask(eng, "¿cuadra con el PRD?")
    assert r1.meta["outcome"] in OK, r1.answer_md
    r2 = ask(eng, why, state=r1.meta["state_json"])
    assert _asked_which(r2) and not eng.translator.calls, (r2.meta["outcome"], r2.answer_md)
    labels = _labels(r2)
    assert len(labels) == 2 and any(x.startswith("MM") for x in labels) and any(x.startswith("Cluster") for x in labels), labels
    assert not any(x.startswith("Summary") for x in labels), labels  # Summary meets the gate: nothing to explain


def test_picking_a_sheet_explains_its_differences(eng):
    r1 = ask(eng, "¿cuadra con el PRD?")
    r2 = ask(eng, "¿por qué?", state=r1.meta["state_json"])
    mm = next(o["id"] for o in r2.meta["clarify_options"] if o["label"].startswith("MM"))
    pick = ask(eng, "ese", state=r2.meta["state_json"], choice=mm)
    assert pick.meta["outcome"] in OK and not eng.translator.calls, pick.answer_md
    assert "MM: cuadra 90,00 %" in pick.answer_md and "causa de las diferencias" in pick.answer_md, pick.answer_md
    assert "Cluster:" not in pick.answer_md and "Summary:" not in pick.answer_md, pick.answer_md  # that sheet only


def test_picking_by_ordinal_works_too(eng):
    r1 = ask(eng, "¿cuadra con el PRD?")
    r2 = ask(eng, "¿por qué?", state=r1.meta["state_json"])
    pick = ask(eng, "la segunda", state=r2.meta["state_json"])
    assert pick.meta["outcome"] in OK and "causa de las diferencias" in pick.answer_md, pick.answer_md


def test_when_every_sheet_meets_the_gate_there_is_nothing_to_choose(tools):
    d = data_access(tools)
    d.state.reports_dir.mkdir(parents=True, exist_ok=True)
    rep = _report(d.state.current().load_id)
    for s in rep["sheets"]:
        s.update(cells_matched=s["cells_compared"], pct=100.0, meets_target=True, diffs=[])
    (d.state.reports_dir / "reconciliation.json").write_text(json.dumps(rep), encoding="utf-8")
    e = make_engine(d)
    r1 = ask(e, "¿cuadra con el PRD?")
    r2 = ask(e, "¿por qué?", state=r1.meta["state_json"])
    assert not _asked_which(r2), r2.answer_md


# ------------------------------------------------------------------ alerts
@pytest.mark.parametrize("why", WHY)
def test_why_after_the_alerts_asks_which_alert(tools, why):
    e = make_engine(data_access(tools))
    r1 = ask(e, "dame las alertas del cierre")
    assert r1.meta["outcome"] in OK, r1.answer_md
    r2 = ask(e, why, state=r1.meta["state_json"])
    assert _asked_which(r2) and not e.translator.calls, (r2.meta["outcome"], r2.answer_md)
    assert len(_labels(r2)) == 3, _labels(r2)  # the synthetic close has three alerts, all shown
    assert all("REVISAR" in x or "ALERTA" in x for x in _labels(r2)), _labels(r2)


def test_picking_an_alert_explains_it_without_the_translator(tools):
    e = make_engine(data_access(tools))
    r1 = ask(e, "dame las alertas del cierre")
    r2 = ask(e, "¿por qué?", state=r1.meta["state_json"])
    for o in r2.meta["clarify_options"]:
        e2 = make_engine(data_access(tools))
        a = ask(e2, "dame las alertas del cierre")
        b = ask(e2, "¿por qué?", state=a.meta["state_json"])
        pick = ask(e2, "ese", state=b.meta["state_json"], choice=o["id"])
        assert pick.meta["outcome"] in OK and not e2.translator.calls, (o["label"], pick.meta["outcome"], pick.answer_md)


def test_the_options_are_the_alerts_that_were_shown(tools):
    e = make_engine(data_access(tools))
    r1 = ask(e, "dame las alertas del cierre")
    r2 = ask(e, "¿por qué?", state=r1.meta["state_json"])
    assert any("Missing Rev" in x for x in _labels(r2)) and any("B/(W) Plan" in x for x in _labels(r2)), _labels(r2)


# ------------------------------------------------------------------ not a meta answer / not that question
def test_why_after_a_data_answer_is_not_asked_which(tools):
    from tests.consulta.v4.e2e_support import REV, q1, s

    e = make_engine(data_access(tools))
    r1 = ask(e, "Revenue de LS", q1(s(measures=[REV], perimeter={"op": "filter", "dim": "Sub-CG", "values": ["LS"]})))
    r2 = ask(e, "¿por qué?", state=r1.meta["state_json"])
    assert not _asked_which(r2), r2.answer_md


def test_why_with_no_earlier_answer_is_unchanged(tools):
    r = ask(make_engine(data_access(tools)), "¿por qué?")
    assert not _asked_which(r), r.answer_md


def test_a_metric_in_the_question_is_not_the_which_question(tools):
    e = make_engine(data_access(tools))
    r1 = ask(e, "dame las alertas del cierre")
    try:
        r2 = ask(e, "¿por qué baja el revenue de LS?", state=r1.meta["state_json"])
    except Exception:  # the translator was reached: fine
        return
    assert not _asked_which(r2), r2.answer_md


# ------------------------------------------------------------------ one item, the exact sheet, the rule behind an alert
def test_a_single_sheet_below_the_gate_is_explained_directly(tools):
    d = data_access(tools)
    d.state.reports_dir.mkdir(parents=True, exist_ok=True)
    rep = _report(d.state.current().load_id)
    rep["sheets"][2].update(cells_matched=2000, pct=100.0, meets_target=True, diffs=[])  # only MM is left below the gate
    (d.state.reports_dir / "reconciliation.json").write_text(json.dumps(rep), encoding="utf-8")
    e = make_engine(d)
    r1 = ask(e, "¿cuadra con el PRD?")
    r2 = ask(e, "¿por qué?", state=r1.meta["state_json"])
    assert not _asked_which(r2) and r2.meta["outcome"] in OK and "MM: cuadra 90,00 %" in r2.answer_md, r2.answer_md


def test_the_sheet_filter_prefers_the_exact_name(eng):
    from app.agents.consulta.v4.meta.sources import MetaSources

    md = MetaSources(eng.data).reconciliation("MM")
    assert [r.label for r in md.rows] == ["MM"], [r.label for r in md.rows]  # «MM» is not also «Summary»


def test_the_option_of_an_alert_is_its_bridge_for_revenue_and_its_rule_otherwise():
    from app.agents.consulta.v4.meta import why as W
    from app.agents.consulta.v4.qpl.schema import PAll

    rev = W.explain_alert("cg-lead:rev-vs-plan:Sub CG › X", PAll(), single_group=False, known_rules=["rev-vs-plan"]).steps[0]
    assert rev.output == "puente" and rev.measures[0].key == "Revenue" and rev.measures[0].vs.base == "plan"
    one = W.explain_alert("cg-lead:sales-vs-plan:Sub CG › X", PAll(), single_group=True, known_rules=[]).steps[0]
    assert one.output == "drivers" and one.measures[0].key == "Sales"
    rule = W.explain_alert("cg-lead:missing-rev:Sub CG", PAll(), single_group=False, known_rules=["missing-rev"]).steps[0]
    assert rule.output == "meta" and rule.meta.source == "alert_rules" and rule.meta.rule == "missing-rev"
    coh = W.explain_alert("cg-lead:bw-coherence:root", PAll(), single_group=False, known_rules=["missing-rev"]).steps[0]
    assert coh.meta.source == "alert_rules" and coh.meta.rule is None  # a coherence control is not a rule of the book: all rules


def test_the_option_of_an_owner_is_the_owner_of_that_one_item():
    from app.agents.consulta.v4.meta import why as W
    from app.agents.consulta.v4.qpl.schema import PAll

    opts = W.options_of("owners", (("Sub-CG", "LS", "Life Sciences"), ("Sub-CG", "I&S", "I&S")), ("a", "b"), PAll(), single_group=False, known_rules=[])
    assert [o[1] for o in opts] == ["Life Sciences", "I&S"]
    st = opts[0][2].steps[0]
    assert st.meta.source == "owners" and st.perimeter.dim == "Sub-CG" and st.perimeter.values == ("LS",)
