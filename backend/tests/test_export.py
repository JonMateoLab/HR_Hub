"""PRD Close export (FR-05). SYNTHETIC unit tests (layout, number formats, determinism, tracking, endpoint)
and the `-m data` lane (real load, reference PRD Sub CG).

TRACE: REQ FR-05, NFR-04, NFR-05, NFR-07 (TDS §5.5, §9); TASK T-export; K-010, K-019
"""

from __future__ import annotations

import hashlib
import sqlite3
import warnings
import zipfile
from pathlib import Path

import openpyxl
import pytest
from fastapi.testclient import TestClient

from app.api.main import create_app
from app.api.state import AppState
from app.engine.export import (
    FALLBACK_TIMESTAMP,
    FMT_AMOUNT,
    FMT_MULTIPLE,
    FMT_RATIO,
    SHEET_ORDER,
    build_prd_close,
    export_prd_close,
)
from app.engine.kpis import UNITS
from app.engine.views import FilterDef, build_view, load_view_defs, resolve, walk
from app.ingest.pipeline import build_load
from app.paths import PRD_REF_PATH
from app.repo.parquet import ParquetRepository
from tests.api.conftest import synthetic_book1_rows
from tests.synthetic import make_raw_book1

warnings.filterwarnings("ignore", message=".*httpx.*")
UNIT_CELLS = {"k$", "k€", "%", "pp", "n"}


@pytest.fixture()
def syn_repo(tmp_path):
    """SYNTHETIC load (invented labels and numbers)."""
    repo = ParquetRepository(tmp_path / "loads")
    repo.save_load(build_load(make_raw_book1(synthetic_book1_rows()), "ab" * 32, "synthetic.xlsx"))
    return repo


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _blocks(ws, n_label: int, first_header: str):
    """Yield (header_row, data_rows[list of tuples]) for each block of a view sheet."""
    rows = list(ws.iter_rows(values_only=True))
    for i, row in enumerate(rows):
        if i > 0 and row[n_label] == first_header and rows[i - 1][n_label] in UNIT_CELLS:
            data = []
            for r in rows[i + 1 :]:
                if all(v is None for v in r):
                    break
                data.append(r)
            yield i + 1, data


def _same(got, want) -> bool:
    """Cell == engine value (xlsx stores floats with 16 significant digits: 1e-12 slack)."""
    if want is None:
        return got == "#DIV/0!"
    return isinstance(got, int | float) and abs(got - want) <= 1e-12 * max(1.0, abs(want))


def _expected(root):
    return [n for n in walk(root) if n.level > 0] + [root]


def test_sheet_layout_headers_units_and_formats_SYNTHETIC(syn_repo, tmp_path):
    out = export_prd_close(syn_repo, tmp_path / "x.xlsx", tracking_db=None)
    wb = openpyxl.load_workbook(out)
    assert wb.sheetnames == [*SHEET_ORDER, "_meta"]
    ws = wb["Sub CG"]
    hdr = next(r for r in range(1, 20) if ws.cell(r, 1).value == "Sub-CG")
    assert ws.cell(hdr, 2).value == "Master Client"
    assert [ws.cell(hdr, c).value for c in (3, 4, 5, 6)] == ["Sales", "Revenue", "CCI", "CCI%"]
    assert ws.cell(hdr - 1, 3).value == "k$" and ws.cell(hdr - 1, 6).value == "%"
    # page-filter block is static text above the header
    assert any(ws.cell(r, 1).value == "G Bucket" for r in range(1, hdr))
    parent, child = ws.cell(hdr + 1, 1), ws.cell(hdr + 2, 2)
    assert parent.font.b and parent.alignment.indent == 0
    assert child.value is not None and child.alignment.indent == 1 and not child.font.b
    assert ws.cell(hdr + 1, 3).number_format == FMT_AMOUNT
    assert ws.cell(hdr + 1, 6).number_format == FMT_RATIO
    last = max(r for r in range(hdr, ws.max_row + 1) if ws.cell(r, 1).value)
    assert ws.cell(last, 1).value == "Grand Total" and ws.cell(last, 1).font.b
    # no formulas, no pivots, no dates inside cells
    for sh in wb.worksheets:
        for row in sh.iter_rows():
            for c in row:
                assert c.data_type != "f" and c.data_type != "d"


def test_numeric_cells_equal_engine_SYNTHETIC(syn_repo, tmp_path):
    out = export_prd_close(syn_repo, tmp_path / "x.xlsx", tracking_db=None)
    wb = openpyxl.load_workbook(out, read_only=True)
    fact, defs = syn_repo.get_fact(), load_view_defs()
    for sheet in ("Sub CG", "Industry", "Evolution"):
        for v in (d for d in defs.values() if d.sheet == sheet):
            src = resolve(v, defs)
            root = build_view(fact, v, defs=defs)
            n = len(src.rows)
            (_, data), *_ = _blocks(wb[sheet], n, src.columns[0].header)
            exp = _expected(root)
            assert len(data) == len(exp)
            for row, node in zip(data, exp, strict=True):
                for j, col in enumerate(src.columns):
                    got = row[n + j]
                    want = node.kpis[col.kpi]
                    assert _same(got, want), (sheet, node.path, col.header)


def test_units_never_mix_in_formats_SYNTHETIC(syn_repo, tmp_path):
    out = export_prd_close(syn_repo, tmp_path / "x.xlsx", tracking_db=None)
    ws = openpyxl.load_workbook(out)["Sub CG"]
    hdr = next(r for r in range(1, 20) if ws.cell(r, 1).value == "Sub-CG")
    defs = load_view_defs()
    for j, col in enumerate(defs["sub-cg"].columns):
        c = ws.cell(hdr + 1, 3 + j)
        want = FMT_RATIO if UNITS[col.kpi] in ("ratio", "pp") else FMT_AMOUNT
        if col.kpi == "B2B":  # book to bill is a number (0,45), never a % (ISSUE-181)
            want = FMT_MULTIPLE
        assert c.number_format == want, col.header


def test_deterministic_bytes_and_properties_SYNTHETIC(syn_repo, tmp_path):
    a = export_prd_close(syn_repo, tmp_path / "a.xlsx", tracking_db=None)
    b = export_prd_close(syn_repo, tmp_path / "sub" / "b.xlsx", tracking_db=None)
    assert _sha(a) == _sha(b)
    assert openpyxl.load_workbook(a).properties.created == FALLBACK_TIMESTAMP
    assert openpyxl.load_workbook(a).properties.modified == FALLBACK_TIMESTAMP
    with zipfile.ZipFile(a) as z:
        assert {i.date_time for i in z.infolist()} == {(2000, 1, 1, 0, 0, 0)}


def test_meta_sheet_SYNTHETIC(syn_repo, tmp_path):
    out = export_prd_close(syn_repo, tmp_path / "x.xlsx", tracking_db=None, reconciliation=None)
    ws = openpyxl.load_workbook(out)["_meta"]
    kv = {ws.cell(r, 1).value: ws.cell(r, 2).value for r in range(1, 14)}
    assert kv["Load id"] == syn_repo.current_load_id()
    assert kv["SHA-256 de Book1"] == "ab" * 32
    assert kv["Versión del motor"]
    # no reconciliation report -> "Sin fuente", never a made-up 100 %
    vals = [ws.cell(r, 4).value for r in range(1, ws.max_row + 1)]
    assert "Sin fuente" in vals


def test_filters_change_output_and_header_block_SYNTHETIC(syn_repo, tmp_path):
    f = {"Country/ Location": FilterDef(include=["Spain"])}
    data, _ = build_prd_close(syn_repo, f, tracking_db=None)
    p = tmp_path / "f.xlsx"
    p.write_bytes(data)
    ws = openpyxl.load_workbook(p)["Sub CG"]
    assert ws.cell(2, 1).value == "Country/ Location (filtro global)" and ws.cell(2, 2).value == "Spain"


def test_missing_rev_sheet_with_tracking_SYNTHETIC(syn_repo, tmp_path):
    db = tmp_path / "t.sqlite"
    with sqlite3.connect(db) as c:
        c.execute(
            "CREATE TABLE missing_rev_tracking (period TEXT NOT NULL, contract TEXT NOT NULL, recoverable INTEGER,"
            " date TEXT, comment TEXT, author TEXT, updated_at TEXT, PRIMARY KEY (period, contract))"
        )
        c.execute(
            "INSERT INTO missing_rev_tracking VALUES (?,?,?,?,?,?,?)",
            ("Sep-Q1", "CON · M1", 1, "2026-11-01", "se factura en octubre", "local", "x"),
        )
    out = export_prd_close(syn_repo, tmp_path / "x.xlsx", tracking_db=db)
    ws = openpyxl.load_workbook(out)["Missing Rev"]
    hdr = next(r for r in range(1, 10) if ws.cell(r, 1).value == "Qtr")
    heads = {ws.cell(hdr, c).value: c for c in range(1, ws.max_column + 1)}
    assert {"¿Recuperable?", "Fecha", "Comentarios"} <= set(heads)
    r = hdr + 1
    assert ws.cell(r, heads["K$"]).value == 150.0
    assert ws.cell(r, heads["¿Recuperable?"]).value == "Sí"
    assert ws.cell(r, heads["Fecha"]).value == "2026-11-01"
    assert ws.cell(r, heads["Comentarios"]).value == "se factura en octubre"
    assert ws.cell(r + 1, 1).value == "Total" and ws.cell(r + 1, heads["K$"]).value == 150.0


def test_endpoint_streams_file_with_filename_SYNTHETIC(syn_repo, tmp_path):
    state = AppState(
        repo=syn_repo,
        auto_book1=None,
        reports_dir=tmp_path / "reports",
        tracking_db=tmp_path / "t.sqlite",
        conversations_db=tmp_path / "c.sqlite",
    )
    with TestClient(create_app(state, autoload=False)) as c:
        r = c.get("/api/export.xlsx")
        assert r.status_code == 200
        cd = r.headers["content-disposition"]
        assert cd.startswith('attachment; filename="PRD-Close-') and cd.endswith(
            f'{syn_repo.current_load_id()}.xlsx"'
        )
        assert r.content[:2] == b"PK"
        assert c.get("/api/export.xlsx").content == r.content  # deterministic over HTTP
        r2 = c.get("/api/export.xlsx", params={"filters": '{"country": "Spain"}'})
        assert r2.status_code == 200 and r2.content != r.content
        assert c.get("/api/export.xlsx", params={"filters": "{bad"}).status_code == 422


# ------------------------------------------------------------------ data lane (real load)
def _ref_sub_cg():
    wb = openpyxl.load_workbook(PRD_REF_PATH, read_only=True, data_only=True)
    grid = [list(r) for r in wb["Sub CG"].iter_rows(min_row=1, max_row=40, values_only=True)]
    wb.close()
    return grid


@pytest.mark.data
def test_real_export_matches_engine_headlines_and_reference(real_repo, tmp_path):
    a = export_prd_close(real_repo, tmp_path / "a.xlsx", tracking_db=None)
    b = export_prd_close(real_repo, tmp_path / "b.xlsx", tracking_db=None)
    assert _sha(a) == _sha(b), "export must be byte-identical across runs"

    fact, defs = real_repo.get_fact(), load_view_defs()
    wb = openpyxl.load_workbook(a, read_only=True)
    n_numeric = 0
    for sheet in SHEET_ORDER[:-1]:
        for v in (d for d in defs.values() if d.sheet == sheet):
            src = resolve(v, defs)
            n = len(src.rows)
            exp = _expected(build_view(fact, v, defs=defs))
            blocks = [d for _, d in _blocks(wb[sheet], n, src.columns[0].header) if len(d) == len(exp)]
            assert any(
                all(
                    _same(row[n + j], node.kpis[c.kpi])
                    for row, node in zip(data, exp, strict=True)
                    for j, c in enumerate(src.columns)
                )
                for data in blocks
            ), f"{sheet}/{v.id}: no exported block equals the engine view"
            n_numeric += len(exp) * len(src.columns)
    assert n_numeric > 1000

    wb2 = openpyxl.load_workbook(a, read_only=True, data_only=True)
    summary = list(wb2["Summary"].iter_rows(values_only=True))
    total = next(r for r in summary if r[0] == "Total")
    assert round(total[2 + 1], 2) == 68491.32  # Rev (k$)
    mr = list(wb2["Missing Rev"].iter_rows(values_only=True))
    hdr = next(i for i, r in enumerate(mr) if r[0] == "Qtr")
    kcol = mr[hdr].index("K$")
    tot = next(r for r in mr[hdr + 1 :] if r[0] == "Total")
    assert round(tot[kcol], 2) == 1253.61
    meta = {r[0]: r[1] for r in wb2["_meta"].iter_rows(max_row=13, values_only=True)}
    assert round(meta["Missing Rev total (k$)"], 2) == 1253.61

    # Sub CG vs the reference PRD (reconciliation tolerance: 0.05 amounts, 0.005 ratios)
    ref = _ref_sub_cg()
    ref_hdr = next(r for r in ref if r[0] == "Sub-CG")
    ref_cols = {" ".join(str(h).split()): j for j, h in enumerate(ref_hdr) if h is not None and j > 1}
    ref_rows = {}
    for r in ref[ref.index(ref_hdr) + 1 :]:
        if r[0] is None:
            break
        ref_rows[str(r[0])] = r
    sc = list(wb2["Sub CG"].iter_rows(values_only=True))
    h = next(i for i, r in enumerate(sc) if r[0] == "Sub-CG")
    our_cols = {str(x): j for j, x in enumerate(sc[h]) if x is not None and j > 1}
    ours = {}
    for r in sc[h + 1 :]:
        if all(v is None for v in r):
            break
        if r[0] is not None:
            ours[str(r[0])] = r
    compared = matched = 0
    for label, rr in ref_rows.items():
        key = "Grand Total" if label == "Grand Total" else label
        assert key in ours, f"Sub CG row {label!r} missing in export"
        for name, j in ref_cols.items():
            if (
                name not in our_cols
                or not isinstance(rr[j], int | float)
                or isinstance(ours[key][our_cols[name]], str)
            ):
                continue
            ratio = name.startswith("CCI%") or "%" in name or name == "B2B"
            tol = 0.005 if ratio else 0.05
            compared += 1
            matched += abs(ours[key][our_cols[name]] - rr[j]) <= tol + 1e-9
    assert compared > 200 and matched / compared >= 0.98, (matched, compared)
