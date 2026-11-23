"""Decisión del controller 2026-11-04 (synthetic users P4, B2): «¿cuadra con el Summary?» / «¿cuadra con el PRD?» /
«¿está reconciliado?» are answered from the reconciliation report, no LLM: per sheet matched or not, the match %, the explained
differences, the gate (>= 98 % per sheet) and the source. A missing or stale report is said, with no figure.

Synthetic report (invented sheets and numbers); the real-report check is in `test_synth_c_cuadre_data.py`."""

from __future__ import annotations

import json

import pytest

from tests.consulta.v4.e2e_support import ask, data_access, make_engine

OK = ("verified", "verified_with_assumption")


def _report(load_id: str, *, mm_pct: float = 90.0) -> dict:
    mm_cmp, mm_ok = 1000, int(1000 * mm_pct / 100)
    diffs = [
        {"sheet": "MM", "path": ["MM", f"G{i}"], "column": "Sales", "sheet_value": 10.0, "engine_value": 11.0, "delta": 1.0,
         "class": "reclassification", "note": "", "row_kind": "group", "view": "mm", "kpi": "Sales"}
        for i in range(mm_cmp - mm_ok)
    ]
    return {
        "load": {"load_id": load_id, "period": {"month": "Sep", "quarter": "Q1"}, "rows": 1},
        "reference": "PRD synthetic.xlsx", "target_pct": 98.0,
        "total": {"cells_compared": 1150, "cells_matched": 1150 - len(diffs), "pct": 99.0},
        "sheets": [
            {"sheet": "Summary", "cells_compared": 150, "cells_matched": 150, "pct": 100.0, "meets_target": True, "diffs": []},
            {"sheet": "MM", "cells_compared": mm_cmp, "cells_matched": mm_ok, "pct": mm_pct, "meets_target": mm_pct >= 98.0, "diffs": diffs},
        ],
    }


@pytest.fixture
def eng(tools):
    d = data_access(tools)
    d.state.reports_dir.mkdir(parents=True, exist_ok=True)
    (d.state.reports_dir / "reconciliation.json").write_text(json.dumps(_report(d.state.current().load_id)), encoding="utf-8")
    return make_engine(d)


def _no_llm(e, q, **kw):
    n = len(e.translator.calls)
    r = ask(e, q, **kw)
    assert len(e.translator.calls) == n, "the LLM was called"
    return r


@pytest.mark.parametrize("q", ["¿cuadra con el Summary?", "¿Cuadra con el Summary del PRD?"])
def test_cuadra_con_el_summary_answers_that_sheet(eng, q):
    r = _no_llm(eng, q)
    assert r.meta["outcome"] in OK and r.meta["path"] == "recognizer", r.answer_md
    assert "No encuentro" not in r.answer_md
    assert "Summary: cuadra 100,00 % (150 de 150 celdas)" in r.answer_md, r.answer_md
    assert "98,00 %" in r.answer_md  # the gate
    assert "MM:" not in r.answer_md  # the sheet asked, not the whole report
    assert "PRD synthetic.xlsx" in r.answer_md  # the source line


@pytest.mark.parametrize("q", ["¿cuadra con el PRD?", "¿está reconciliado?"])
def test_the_whole_report_lists_every_sheet_with_gate_and_source(eng, q):
    r = _no_llm(eng, q)
    assert r.meta["outcome"] in OK, r.answer_md
    assert "Summary: cuadra 100,00 %" in r.answer_md and "MM: cuadra 90,00 % (900 de 1.000 celdas)" in r.answer_md
    assert "1 de 2 hojas alcanzan el objetivo de 98,00 %" in r.answer_md
    assert "todas tienen causa" in r.answer_md  # the explained differences
    assert "PRD synthetic.xlsx" in r.answer_md


def test_a_sheet_below_the_gate_says_it_does_not_meet_it(eng):
    r = _no_llm(eng, "¿cuadra el MM con el PRD?")
    assert "MM: cuadra 90,00 %" in r.answer_md and "no alcanza el objetivo" in r.answer_md, r.answer_md


def test_a_missing_report_is_said_and_gives_no_figure(tools):
    e = make_engine(data_access(tools))
    r = _no_llm(e, "¿cuadra con el Summary?")
    assert "no medida" in r.answer_md and "%" not in r.answer_md.replace("Verificada", ""), r.answer_md


def test_a_stale_report_is_said_and_gives_no_figure(tools):
    d = data_access(tools)
    d.state.reports_dir.mkdir(parents=True, exist_ok=True)
    (d.state.reports_dir / "reconciliation.json").write_text(json.dumps(_report("otra-carga")), encoding="utf-8")
    r = _no_llm(make_engine(d), "¿cuadra con el PRD?")
    assert "otra carga" in r.answer_md and "100,00" not in r.answer_md and "90,00" not in r.answer_md, r.answer_md
