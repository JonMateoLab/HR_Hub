"""Deterministic Excel export of the PRD Close (FR-05, TDS §5.5).

One sheet per PRD sheet (same names, same column headers, same row-field captions), static values only
(no pivots, no formulas), a ``_meta`` sheet with the load identity and per-sheet reconciliation.
Every number is read from the engine (``ViewNode.kpis`` / the Book1 fact) at ONE call site, ``_num``;
nothing is recomputed or rounded here. Number formats follow the KPI unit (k$ / k€ -> ``#,##0.0``;
ratio / pp -> ``0.0%``; count -> ``#,##0``) and a unit row above every header states the unit (NFR-07).

Determinism (NFR-04, TDS §9 inv. 5): no timestamps inside cells; core properties created/modified are the
load timestamp (a fixed epoch when the manifest carries none); stable sheet/row/column order; the zip is
rewritten with fixed entry dates, so two runs over the same load are byte-identical.

CLI: ``uv run python -m app.engine.export --out ../exports/PRD-Close-<period>-<loadid>.xlsx``

TRACE: REQ FR-05, NFR-04, NFR-05, NFR-07 (TDS §5.5, §9); TASK T-export; K-010, K-018, K-019, K-021, K-030
"""

from __future__ import annotations

import argparse
import io
import json
import re
import sys
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import column_index_from_string, get_column_letter
from openpyxl.worksheet.worksheet import Worksheet
from openpyxl.writer.excel import ExcelWriter

from app.engine.kpis import UNITS
from app.engine.views import (
    FilterDef,
    ViewDef,
    ViewNode,
    apply_filters,
    build_view,
    load_view_defs,
    resolve,
    view_digest,
    walk,
)
from app.paths import DATA_DIR, REPORTS_DIR
from app.repo.base import FinancialsRepository
from app.semantic.catalog_v3 import multiple_ratio_keys

EXPORT_VERSION = "1"
SHEET_ORDER = [
    "Summary", "Sub CG", "Sub Ind", "Cluster", "Client Segment", "MM", "Responsable",
    "Industry", "Evolution", "SG", "Client Detail PRD", "Missing Rev",
]  # fmt: skip
TOTAL_LABEL_SHEETS = {"Summary", "SG", "Evolution"}  # the PRD prints "Total", the others "Grand Total"
FALLBACK_TIMESTAMP = datetime(2000, 1, 1, 0, 0, 0)  # manifest without a load timestamp
ZIP_DATE = (2000, 1, 1, 0, 0, 0)
BLANK_LABEL = "(blank)"
NO_SOURCE = "Sin fuente"
DIV0 = "#DIV/0!"

FMT_AMOUNT = "#,##0.0"
FMT_RATIO = "0.0%"
FMT_COUNT = "#,##0"
FMT_MULTIPLE = "0.00"  # B2B (book to bill): a number, never a % (ISSUE-181)
NUMBER_FORMAT = {
    "k$": FMT_AMOUNT, "k€": FMT_AMOUNT, "ratio": FMT_RATIO, "pp": FMT_RATIO, "count": FMT_COUNT, "x": FMT_MULTIPLE,
}  # fmt: skip
UNIT_TEXT = {"k$": "k$", "k€": "k€", "ratio": "%", "pp": "pp", "count": "n", "x": ""}


def _unit(kpi: str) -> str:
    """Engine unit of a KPI, or «x» for a ratio of kind `multiple` (B2B)."""
    return "x" if kpi in multiple_ratio_keys() else UNITS[kpi]

BOLD = Font(bold=True)
TITLE_FONT = Font(bold=True, size=13)
UNIT_FONT = Font(italic=True, color="666666")
HEADER_FILL = PatternFill("solid", fgColor="D9D9D9")
TOTAL_FILL = PatternFill("solid", fgColor="F2F2F2")

BW_NOTE = "B/(W) Plan: variante Operations (como el PRD); estándar en Evolution (ADR-0003)"
BW_OPERATIONS = "Operations (como el PRD)"
BW_STANDARD = "estándar"
BW_NONE = "Sin B/(W) Plan"

MR_SG_COLUMNS = ["AMS", "IMS", "SI", "SC", "CON", "BPMS"]
MR_LEADING = [
    "Qtr", "Month", "Country", "Industry", "MC", "MC Name", "Contract number", "Contrato/oportunidad",
    "Service Dimension", "Type of Work", "SG", "MR / NOLBA",
]  # fmt: skip
MR_TRACKING = ["¿Recuperable?", "Fecha", "Comentarios"]
MR_TRACKING_EXTRA = [
    "Responsable",
    "Estado",
    "Actualizado por",
    "Actualizado",
]  # B6: who owns / who last edited
MR_KEY_COLUMN = "Clave seguimiento"
MR_SOURCE = {  # PRD header -> Book1 column (MR / NOLBA has no Book1 source: left empty)
    "Qtr": "Quarter", "Month": "Month", "Country": "Country/ Location", "Industry": "Industry",
    "MC": "Master Client Level 1#", "MC Name": "Master Client Level 1 Name",
    "Contract number": "Contract Number", "Contrato/oportunidad": "Contract Name",
    "Service Dimension": "Service Dimension", "Type of Work": "Type of Work", "SG": "Service Group",
}  # fmt: skip


# ---------------------------------------------------------------- load context
def _num(v: float | None) -> float | str:
    """THE single call site for a numeric cell: the engine value as is; Excel's #DIV/0! for None."""
    return DIV0 if v is None else float(v)


def _read_meta(repo: FinancialsRepository, load_id: str) -> dict[str, Any]:
    return repo.get_meta(load_id)


def period_key(manifest: dict[str, Any], fy: str | None, load_id: str) -> str:
    """Same key as api.state.LoadedData.period_key (tracking rows are stored under it)."""
    p = manifest.get("period") or {}
    return "-".join(x for x in (fy, p.get("month"), p.get("quarter")) if x) or load_id


def load_timestamp(manifest: dict[str, Any]) -> datetime:
    for k in ("loaded_at", "created_at", "ingested_at"):
        v = manifest.get(k)
        if v:
            return datetime.fromisoformat(str(v)).replace(tzinfo=None)
    return FALLBACK_TIMESTAMP


def default_filename(manifest: dict[str, Any], fy: str | None, load_id: str) -> str:
    return f"PRD-Close-{period_key(manifest, fy, load_id)}-{load_id}.xlsx"


def _reconciliation_for(load_id: str) -> dict[str, Any] | None:
    p = REPORTS_DIR / "reconciliation.json"
    if not p.exists():
        return None
    rep = json.loads(p.read_text(encoding="utf-8"))
    return rep if rep.get("load", {}).get("load_id") == load_id else None


# ---------------------------------------------------------------- header helpers
def _filter_text(f: FilterDef) -> str:
    if f.include is not None:
        items = [BLANK_LABEL if v is None else str(v) for v in f.include]
        return items[0] if len(items) == 1 else "(Multiple Items)"
    return "(Multiple Items)" if f.exclude else "(All)"


def filter_lines(view: ViewDef, global_filters: dict[str, FilterDef] | None) -> list[tuple[str, str]]:
    """Static page-filter block: global (FR-12) filters first, then the pivot's own page filters."""
    lines = [(f"{dim} (filtro global)", _filter_text(f)) for dim, f in (global_filters or {}).items()]
    lines += [(dim, _filter_text(f)) for dim, f in view.filters.items()]
    for dim, items in view.hidden_row_items.items():
        lines.append((f"{dim} (ocultos)", f"{len(items)} elemento(s)"))
    return lines or [("Filtros", "(All)")]


def _display_headers(view: ViewDef, source: ViewDef) -> list[str]:
    """Column headers as the PRD sheet prints them (Summary renames some of the SG YTD ones)."""
    rename = {src: sheet for sheet, src in view.column_aliases.items()}
    return [rename.get(c.header, c.header) for c in source.columns]


def _block_title(view: ViewDef) -> str:
    if view.block:
        return f"Responsable {view.block}"
    return view.id


def _location_key(view: ViewDef) -> tuple[int, int]:
    m = re.match(r"([A-Z]+)(\d+)", view.location or "")
    return (int(m.group(2)), column_index_from_string(m.group(1))) if m else (0, 0)


def bw_variant(defs: dict[str, ViewDef], sheet: str) -> str:
    """B/(W) Plan variant a sheet carries, read from its view columns (ADR-0003): Summary and SG use the
    Operations KPIs as the PRD does; the other sheets the standard ones; Missing Rev has none."""
    kpis = {
        c.kpi
        for v in defs.values()
        if v.sheet == sheet
        for c in resolve(v, defs).columns
        if c.kpi
        in (
            "Sales B/(W) Plan",
            "Revenue B/(W) Plan",
            "Sales B/(W) Plan Operations",
            "Revenue B/(W) Plan Operations",
        )
    }
    if not kpis:
        return BW_NONE
    ops = {k for k in kpis if k.endswith("Operations")}
    return BW_OPERATIONS if ops == kpis else BW_STANDARD if not ops else f"{BW_OPERATIONS} + {BW_STANDARD}"


def _write_bw_note(ws: Worksheet) -> None:
    """Visible note in the first empty row under the title/filter block of Summary (no cell is moved)."""
    r = 2
    while r < 12 and any(c.value is not None for c in ws[r]):
        r += 1
    c = ws.cell(r, 1, BW_NOTE)
    c.font = UNIT_FONT


def views_of_sheet(defs: dict[str, ViewDef], sheet: str) -> list[ViewDef]:
    """Blocks of a sheet in PRD reading order (row, then column of the pivot location)."""
    vs = [v for v in defs.values() if v.sheet == sheet]
    return sorted(vs, key=lambda v: (_location_key(v), v.id))


# ---------------------------------------------------------------- sheet writers
def _write_view_block(
    ws: Worksheet,
    r: int,
    view: ViewDef,
    root: ViewNode,
    defs: dict[str, ViewDef],
    global_filters: dict[str, FilterDef] | None,
    title: str,
) -> int:
    """Writes one view block starting at row ``r``; returns the next free row."""
    source = resolve(view, defs)
    n = max(len(source.rows), 1)
    headers = _display_headers(view, source)
    captions = view.row_captions or source.row_captions or source.rows
    ws.cell(r, 1, title).font = TITLE_FONT
    r += 1
    for name, text in filter_lines(source, global_filters):
        ws.cell(r, 1, name)
        ws.cell(r, 2, text)
        r += 1
    r += 1
    units = [_unit(c.kpi) for c in source.columns]
    for j, u in enumerate(units):
        cell = ws.cell(r, n + 1 + j, UNIT_TEXT[u])
        cell.font = UNIT_FONT
        cell.alignment = Alignment(horizontal="right")
    r += 1
    for j in range(n):
        ws.cell(r, 1 + j, captions[j] if j < len(captions) else "")
    for j, h in enumerate(headers):
        ws.cell(r, n + 1 + j, h)
    for j in range(1, n + len(headers) + 1):
        c = ws.cell(r, j)
        c.font, c.fill = BOLD, HEADER_FILL
        c.alignment = Alignment(horizontal="left" if j <= n else "right", wrap_text=True)
    r += 1

    def put(r: int, label: str, node: ViewNode, level: int, bold: bool) -> None:
        lc = ws.cell(r, max(level, 1), label)
        lc.alignment = Alignment(indent=max(level - 1, 0))
        if bold:
            lc.font = BOLD
        for j, col in enumerate(source.columns):
            c = ws.cell(r, n + 1 + j, _num(node.kpis[col.kpi]))
            c.number_format = NUMBER_FORMAT[_unit(col.kpi)]
            if bold:
                c.font = BOLD
                c.fill = TOTAL_FILL
        if bold:
            lc.fill = TOTAL_FILL

    for node in walk(root):
        if node.level == 0:
            continue
        label = BLANK_LABEL if node.label is None else str(node.label)
        put(r, label, node, node.level, bold=bool(node.children))
        r += 1
    if source.grand_total:
        put(r, "Total" if view.sheet in TOTAL_LABEL_SHEETS else "Grand Total", root, 1, bold=True)
        r += 1
    return r + 1


def _tracking_rows(db: Path | None, period: str) -> dict[str, Any]:
    """Tracking of the period from the store (read-only; no file = nothing tracked)."""
    from app.api import missing_rev as MR

    return MR.read_tracking(db, period)


def _clean(v: Any) -> Any:
    if v is None or (isinstance(v, float) and v != v):
        return None
    if isinstance(v, str) and v.isdigit() and not v.startswith("0"):
        return int(v)
    return v.item() if hasattr(v, "item") else v


def missing_rev_rows(fact: pd.DataFrame) -> pd.DataFrame:
    return fact[(fact["B"] == "Missing Revenues") & (fact["Missing Revenues"] != 0)]


def _block_map(defs: dict[str, ViewDef]) -> dict[str, str]:
    from app.api import missing_rev as MR

    return MR.block_map(defs)


def _block(sub_ind: Any, bmap: dict[str, str] | None) -> str | None:
    return None if sub_ind is None or not bmap else bmap.get(str(sub_ind).casefold())


def _estado_text(t: Any) -> str:
    from app.api import missing_rev as MR

    return MR.ESTADO_LABEL[t.estado if t is not None else "sin_revisar"]


def _write_missing_rev(
    ws: Worksheet,
    fact: pd.DataFrame,
    tracking: dict[str, Any],
    title: str,
    bmap: dict[str, str] | None = None,
) -> dict[str, float]:
    ws.cell(1, 1, title).font = TITLE_FONT
    ws.cell(2, 1, "Missing Revenues")
    ws.cell(
        2,
        2,
        "Filas 'Missing Revenues' de Book1; seguimiento (K-019) en la primera fila de cada clave; Responsable = bloque del Sub-Ind",
    )
    headers = [
        *MR_LEADING,
        "K$",
        *MR_SG_COLUMNS,
        "Total",
        "CCI K$",
        *MR_TRACKING,
        *MR_TRACKING_EXTRA,
        MR_KEY_COLUMN,
    ]
    hr = 5
    units = {"K$": "k$", "Total": "k$", "CCI K$": "k$", **{s: "k$" for s in MR_SG_COLUMNS}}
    for j, h in enumerate(headers, start=1):
        if h in units:
            c = ws.cell(hr - 1, j, UNIT_TEXT[units[h]])
            c.font, c.alignment = UNIT_FONT, Alignment(horizontal="right")
        c = ws.cell(hr, j, h)
        c.font, c.fill = BOLD, HEADER_FILL
    col = {h: i for i, h in enumerate(headers, start=1)}
    mr = missing_rev_rows(fact)
    seen: set[str] = set()
    totals = {"K$": 0.0, "CCI K$": 0.0, **{s: 0.0 for s in MR_SG_COLUMNS}}
    r = hr + 1
    for rec in mr.to_dict("records"):
        for h, src in MR_SOURCE.items():
            ws.cell(r, col[h], _clean(rec.get(src)))
        amount, cci, sg = float(rec["Missing Revenues"]), float(rec["Missing CCI"]), str(rec["Service Group"])
        ws.cell(r, col["K$"], _num(amount))
        if sg in MR_SG_COLUMNS:
            ws.cell(r, col[sg], _num(amount)).number_format = FMT_AMOUNT
            totals[sg] += amount
        ws.cell(r, col["Total"], _num(amount))
        ws.cell(r, col["CCI K$"], _num(cci))
        for h in ("K$", "Total", "CCI K$"):
            ws.cell(r, col[h]).number_format = FMT_AMOUNT
        key = f"{sg} · {rec['Master Client Level 1#']}"
        ws.cell(r, col[MR_KEY_COLUMN], key)
        ws.cell(r, col["Responsable"], _block(rec.get("Sub-Ind"), bmap))
        if key not in seen:
            seen.add(key)
            t = tracking.get(key)
            ws.cell(r, col["Estado"], _estado_text(t))
            if t is not None:
                ws.cell(
                    r,
                    col["¿Recuperable?"],
                    {"si": "Sí", "no": "No", "parcial": "Parcial"}.get(t.recoverability or ""),
                )
                ws.cell(r, col["Fecha"], t.date)
                ws.cell(r, col["Comentarios"], t.comment)
                ws.cell(r, col["Actualizado por"], t.author if t.updated_at else None)
                ws.cell(
                    r, col["Actualizado"], t.updated_at[:10] if t.updated_at else None
                )  # day of the last edit (data, not wall clock)
        totals["K$"] += amount
        totals["CCI K$"] += cci
        r += 1
    ws.cell(r, 1, "Total").font = BOLD
    for h in ("K$", "Total", "CCI K$", *MR_SG_COLUMNS):
        v = totals["K$"] if h == "Total" else totals[h]
        c = ws.cell(r, col[h], _num(v))
        c.font, c.fill, c.number_format = BOLD, TOTAL_FILL, FMT_AMOUNT
    ws.cell(r, 1).fill = TOTAL_FILL
    return totals


def _write_meta(
    wb: Workbook,
    *,
    manifest: dict[str, Any],
    load_id: str,
    period_label: str,
    global_filters: dict[str, FilterDef] | None,
    view_rows: list[tuple[str, str, int, str]],
    recon: dict[str, Any] | None,
    mr_total: float,
    n_div0: int,
    bw_variants: dict[str, str],
) -> None:
    ws = wb.create_sheet("_meta")
    rows: list[tuple[str, Any]] = [
        ("Informe", "PRD Close exportado por SPP Monitor (valores estáticos, sin dinámicas)"),
        ("Load id", load_id),
        ("SHA-256 de Book1", manifest.get("sha256", NO_SOURCE)),
        ("Periodo", period_label),
        ("Versión del motor", manifest.get("engine_version", NO_SOURCE)),
        ("Versión del exportador", EXPORT_VERSION),
        ("Generado a partir de", f"{manifest.get('source_file', NO_SOURCE)} (carga {load_id})"),
        ("Filas de Book1", manifest.get("rows", NO_SOURCE)),
        (
            "Filtros globales",
            "; ".join(f"{d}={_filter_text(f)}" for d, f in (global_filters or {}).items()) or "(All)",
        ),
        ("Missing Rev total (k$)", mr_total),
        ("Celdas #DIV/0! (KPI no significativo)", n_div0),
        ("Unidades", "k$ (Sales/Revenue/CCI/backlog) y k€ (Restated/PY) nunca se mezclan; % y pp como 0,0 %"),
        ("Sin fuente", "TOW Mix / S&C Mix del Summary y la columna 'MR / NOLBA': no están en el motor"),
    ]
    for i, (k, v) in enumerate(rows, start=1):
        ws.cell(i, 1, k).font = BOLD
        ws.cell(i, 2, v)
    r = len(rows) + 2
    for j, h in enumerate(("Hoja", "Vista", "Nodos", "Huella de la vista (SHA-256)"), start=1):
        c = ws.cell(r, j, h)
        c.font, c.fill = BOLD, HEADER_FILL
    for sheet, view_id, n_nodes, digest in view_rows:
        r += 1
        for j, v in enumerate((sheet, view_id, n_nodes, digest), start=1):
            ws.cell(r, j, v)
    r += 2
    for j, h in enumerate(
        ("Hoja", "Celdas comparadas", "Celdas idénticas", "Reconciliación", "Variante B/(W) Plan"), start=1
    ):
        c = ws.cell(r, j, h)
        c.font, c.fill = BOLD, HEADER_FILL
    by_sheet = {s["sheet"]: s for s in (recon or {}).get("sheets", [])}
    for sheet in SHEET_ORDER:
        r += 1
        s = by_sheet.get(sheet)
        ws.cell(r, 1, sheet)
        ws.cell(r, 5, bw_variants.get(sheet, BW_NONE))
        if s is None or s.get("pct") is None:
            ws.cell(r, 2, NO_SOURCE)
            ws.cell(r, 3, NO_SOURCE)
            ws.cell(r, 4, NO_SOURCE)
        else:
            ws.cell(r, 2, s["cells_compared"])
            ws.cell(r, 3, s["cells_matched"])
            ws.cell(r, 4, s["pct"] / 100.0).number_format = FMT_RATIO
    ws.column_dimensions["A"].width = 38
    ws.column_dimensions["B"].width = 44
    ws.column_dimensions["C"].width = 18
    ws.column_dimensions["D"].width = 70
    ws.column_dimensions["E"].width = 34


# ---------------------------------------------------------------- workbook
def _normalise_zip(raw: bytes) -> bytes:
    """Rewrites the archive with fixed entry dates so the bytes do not depend on the wall clock."""
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(raw)) as zin, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zout:
        for info in zin.infolist():
            zi = zipfile.ZipInfo(info.filename, date_time=ZIP_DATE)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o600 << 16
            zi.create_system = 3
            zout.writestr(zi, zin.read(info.filename))
    return out.getvalue()


def build_prd_close(
    repo: FinancialsRepository,
    filters: dict[str, FilterDef] | None = None,
    *,
    load_id: str | None = None,
    fy: str | None = None,
    tracking_db: Path | None = DATA_DIR / "missing_rev_tracking.sqlite",
    reconciliation: dict[str, Any] | None = None,
    defs: dict[str, ViewDef] | None = None,
) -> tuple[bytes, dict[str, Any]]:
    """Builds the workbook in memory. Returns (xlsx bytes, info{load_id, period, filename})."""
    load_id = load_id or repo.current_load_id()
    if not load_id:
        raise LookupError("No load available to export")
    manifest = repo.get_manifest(load_id)
    fact = repo.get_fact(load_id)
    fy = fy if fy is not None else _read_meta(repo, load_id).get("fy")
    defs = defs or load_view_defs()
    if reconciliation is None:
        reconciliation = _reconciliation_for(load_id)
    pkey = period_key(manifest, fy, load_id)
    p = manifest.get("period") or {}
    period_label = f"{p.get('month')} {fy}" if p.get("month") and fy else pkey
    stamp = load_timestamp(manifest)

    wb = Workbook()
    wb.remove(wb.active)
    view_rows: list[tuple[str, str, int, str]] = []
    n_div0 = 0
    mr_total = 0.0
    for sheet in SHEET_ORDER:
        ws = wb.create_sheet(sheet)
        title = f"{sheet} · PRD Close {period_label} · carga {load_id}"
        if sheet == "Missing Rev":
            data = apply_filters(fact, filters, "raw") if filters else fact
            mr_total = _write_missing_rev(
                ws, data, _tracking_rows(tracking_db, pkey), title, _block_map(defs)
            )["K$"]
            view_rows.append((sheet, "missing-rev", len(missing_rev_rows(data)), NO_SOURCE))
            widths = {1: 8, 2: 8, 3: 10, 4: 14, 5: 12, 6: 34, 7: 16, 8: 40, 9: 24, 10: 18}
        else:
            blocks = views_of_sheet(defs, sheet)
            r = 1
            multi = len(blocks) > 1
            for v in blocks:
                # Deliberately evaluated on the in-memory frame (repo.get_fact): the workbook's byte-for-byte hash is a
                # determinism contract and pandas' compensated sums differ from SQL SUM in the last ulp for ~5 % of
                # cells (SQLite = math.fsum, pandas = Kahan noise). Same values to 1e-9, different bytes.
                root = build_view(fact, v, defs=defs, global_filters=filters)
                n_div0 += sum(1 for nd in walk(root) for x in nd.kpis.values() if x is None)
                view_rows.append((sheet, v.id, sum(1 for _ in walk(root)) - 1, view_digest(root)))
                block_title = f"{title} · {_block_title(v)}" if multi else title
                r = _write_view_block(ws, r, v, root, defs, filters, block_title)
            n = max(len(resolve(blocks[0], defs).rows), 1)
            widths = {j: 30 for j in range(1, n + 1)}
            ws.freeze_panes = None
            if sheet == "Summary":
                _write_bw_note(ws)
        for j in range(1, ws.max_column + 1):
            ws.column_dimensions[get_column_letter(j)].width = widths.get(j, 14)
    _write_meta(
        wb,
        manifest=manifest,
        load_id=load_id,
        period_label=period_label,
        global_filters=filters,
        view_rows=view_rows,
        recon=reconciliation,
        mr_total=mr_total,
        n_div0=n_div0,
        bw_variants={sh: bw_variant(defs, sh) for sh in SHEET_ORDER},
    )

    props = wb.properties
    props.creator, props.lastModifiedBy = "SPP Monitor", "SPP Monitor"
    props.title = f"PRD Close {period_label} ({load_id})"
    props.created = props.modified = stamp
    buf = io.BytesIO()
    archive = zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED)
    ExcelWriter(wb, archive).save()  # not save_workbook(): it overwrites `modified` with the wall clock
    info = {"load_id": load_id, "period": pkey, "filename": default_filename(manifest, fy, load_id)}
    return _normalise_zip(buf.getvalue()), info


def export_prd_close(
    repo: FinancialsRepository,
    path: Path,
    filters: dict[str, FilterDef] | None = None,
    **kwargs: Any,
) -> Path:
    """Writes the PRD Close workbook to ``path`` (parents created) and returns it."""
    data, _ = build_prd_close(repo, filters, **kwargs)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


# ---------------------------------------------------------------- CLI
def main(argv: list[str] | None = None) -> int:
    from app.repo.factory import default_repository

    ap = argparse.ArgumentParser(description="Export the PRD Close of a load to .xlsx (FR-05)")
    ap.add_argument("--out", type=Path, help="output file (default exports/PRD-Close-<period>-<loadid>.xlsx)")
    ap.add_argument("--load", help="load id (default: current)")
    ap.add_argument("--filters", help="global filters, compact JSON as the API (country, dimension, ...)")
    args = ap.parse_args(sys.argv[1:] if argv is None else argv)
    repo = default_repository()
    load_id = args.load or repo.current_load_id()
    if not load_id:
        print("No load available (run `make ingest` first)", file=sys.stderr)
        return 2
    gf = None
    if args.filters:
        from app.api import filters as F

        gf = F.to_engine(F.parse_filters(args.filters), repo.get_fact(load_id))
    data, info = build_prd_close(repo, gf, load_id=load_id)
    out = args.out or Path("../exports") / info["filename"]
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(data)
    import hashlib

    print(f"{out}  sha256={hashlib.sha256(data).hexdigest()}  ({len(data)} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
