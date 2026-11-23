"""B2 (decisión del controller 2026-11-04) on the real close: the answer repeats the reconciliation report, sheet by sheet."""

from __future__ import annotations

import json
import shutil

import pytest

from app.agents.diagnostico.engine import fmt_num
from tests.consulta.v4.e2e_support import ask, data_access, make_engine

pytestmark = pytest.mark.data


@pytest.fixture(scope="module")
def eng(real_tools):
    from app.paths import REPORTS_DIR

    d = data_access(real_tools)
    d.state.reports_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy(REPORTS_DIR / "reconciliation.json", d.state.reports_dir / "reconciliation.json")
    return make_engine(d)


def _report():
    from app.paths import REPORTS_DIR

    return json.loads((REPORTS_DIR / "reconciliation.json").read_text(encoding="utf-8"))


def test_cuadra_con_el_summary_matches_the_report(eng):
    n = len(eng.translator.calls)
    r = ask(eng, "¿cuadra con el Summary?")
    assert len(eng.translator.calls) == n and r.meta["outcome"] == "verified", r.answer_md
    sh = next(s for s in _report()["sheets"] if s["sheet"] == "Summary")
    assert f"Summary: cuadra {fmt_num(sh['pct'], 2)} %" in r.answer_md, r.answer_md
    assert f"{fmt_num(float(sh['cells_matched']), 0)} de {fmt_num(float(sh['cells_compared']), 0)} celdas" in r.answer_md
    assert "Sub CG:" not in r.answer_md and "Fuente:" in r.answer_md


def test_cuadra_con_el_prd_lists_each_sheet_of_the_report_with_its_gate(eng):
    r = ask(eng, "¿cuadra con el PRD?")
    rep = _report()
    for sh in rep["sheets"]:
        assert f"{sh['sheet']}: cuadra {fmt_num(sh['pct'], 2)} %" in r.answer_md, (sh["sheet"], r.answer_md)
    below = [s["sheet"] for s in rep["sheets"] if s["pct"] < rep["target_pct"]]
    for name in below:
        line = next(x for x in r.answer_md.splitlines() if x.startswith(f"- {name}: cuadra"))
        assert "no alcanza el objetivo" in line, line
    assert f"{len(rep['sheets']) - len(below)} de {len(rep['sheets'])} hojas alcanzan el objetivo" in r.answer_md
