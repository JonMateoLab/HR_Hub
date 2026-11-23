"""Close draft: an undefined KPI (zero denominator) is written "n/s", never as a made-up 0 (ISSUE-032).

The engine keeps 0.0 for `IF(den=0, 0, ...)` KPIs (parity with Excel, reconciliation needs it); the draft is the
presentation layer and must tell "0" from "not defined". SYNTHETIC data only; structural assertions.

TRACE: REQ FR-15; non-negotiables 2, 6; ISSUE-032
"""

from __future__ import annotations

import re
from collections.abc import Callable

from app.api.state import AppState
from app.close_draft import build_draft
from app.ingest.pipeline import build_load
from app.repo.parquet import ParquetRepository
from tests.api.conftest import synthetic_book1_rows
from tests.synthetic import make_raw_book1

PY_COLS = ("Sales Prior Year", "Revenue Prior Year", "Contract CI Prior Year")
GILC_METRICS = ("Sales GILC%", "Rev GILC%", "Rev GILC% (Missing Rev incl)")


def _state(tmp_path, tweak: Callable[[dict], None]) -> AppState:
    rows = synthetic_book1_rows()
    for r in rows:
        tweak(r)
    repo = ParquetRepository(tmp_path / "loads")
    repo.save_load(build_load(make_raw_book1(rows), "ef" * 32, "synthetic.xlsx"))
    st = AppState(
        repo=repo,
        auto_book1=None,
        reports_dir=tmp_path / "reports",
        tracking_db=tmp_path / "t.sqlite",
        conversations_db=tmp_path / "c.sqlite",
    )
    st.ensure_loaded()
    return st


def _text(draft) -> str:
    return "\n".join(p for s in draft.sections for p in s.paragraphs)


def _zero_py(r: dict) -> None:
    for c in PY_COLS:
        r[c] = 0.0


def test_total_gilc_with_py_zero_reads_ns_not_zero_percent(tmp_path):
    d = build_draft(_state(tmp_path, _zero_py))
    text = _text(d)
    assert "GILC Sales de n/s" in text
    assert "GILC Revenue de n/s" in text
    assert "• GILC Revenue: n/s" in text
    assert not re.search(r"GILC[^.\n]*? de [+−-]?0,0 %", text)
    assert not re.search(r"GILC Revenue: [+−-]?0,0 %", text)
    # no figure is registered for an undefined KPI
    assert not any(f.metric in GILC_METRICS and f.scope == "Total" for f in d.facts)


def test_row_gilc_with_py_zero_is_not_significant_in_tables(tmp_path):
    def tweak(r: dict) -> None:
        if r["Sub-CG"] == "I&S":
            _zero_py(r)

    d = build_draft(_state(tmp_path, tweak))
    tbl = next(
        c
        for s in d.sections
        for c in s.components
        if c["type"] == "table" and c["title"] == "Sales por Sub-CG"
    )
    ins = next(r for r in tbl["rows"] if "I&S" in r["label"])
    assert ins["values"]["Sales GILC%"]["value"] is None
    top = next(r for r in tbl["rows"] if "Top Client" in r["label"])
    assert top["values"]["Sales GILC%"]["value"] is not None


def test_cci_plan_reference_missing_is_ns_not_zero(tmp_path):
    def tweak(r: dict) -> None:
        r["Revenue Plan"] = 0.0
        r["Contract CI Plan"] = 0.0

    d = build_draft(_state(tmp_path, tweak))
    cci = next(s for s in d.sections if s.id == "cci").paragraphs[0]
    assert "n/s" in cci
    assert not any(f.metric in ("CCI% Plan", "CCI% B/(W) Plan") and f.scope == "Total" for f in d.facts)


def test_zero_denominator_kpis_helper():
    from app.engine.kpis import zero_denominator_kpis

    assert "Sales GILC%" in zero_denominator_kpis({"Sales Prior Year": 0.0, "Sales Restated": 5.0})
    assert "Sales GILC%" not in zero_denominator_kpis({"Sales Prior Year": 10.0, "Revenue": 1.0})
    assert "CCI%" in zero_denominator_kpis({"Revenue": 0.0, "Contract CI": 3.0})
    # float residue is zero, like the engine's own guard
    assert "Rev GILC%" in zero_denominator_kpis({"Revenue Prior Year": 1e-13})


def test_engine_still_returns_zero_for_excel_parity():
    from app.engine.kpis import compute_kpis

    sums = {"Sales Prior Year": 0.0, "Revenue Prior Year": 0.0, "Sales Restated": 5.0}
    out = compute_kpis(sums, ["Sales GILC%", "Rev GILC%"])
    assert out == {"Sales GILC%": 0.0, "Rev GILC%": 0.0}
