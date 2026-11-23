"""Reconciliation of the engine against the reference PRD close (every sheet, cell by cell).

For each PRD sheet the pivot region (``location`` from the view definition) is read as values,
the header row is the row holding the first row-field caption, outer row labels are filled down
(tabular pivot layout) and columns are matched by their stripped display name. Tolerance: 0.05 for
amounts, 0.005 for ratios (never loosened). ``#DIV/0!`` in Excel <-> ``None`` in the engine is a
match plus a DQ flag. Differences are classified as reclassification (an equal and opposite amount
appears in another group of the same level), label (the row only matched after whitespace
normalisation) or unknown. The Missing Rev sheet is a manual list: it is compared against the
``Missing Revenues`` rows of Book1 per (Master Client #, SG) and per-SG totals.

CLI: ``uv run python -m app.engine.reconcile [--sheet "Sub CG"] [--prd PATH]``

TRACE: REQ FR-04 (TDS §5.4); TASK T1-reconcile; K-005, K-014, K-016, K-017, K-021
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import openpyxl
import pandas as pd
from openpyxl.utils import range_boundaries

from app.engine.kpis import UNITS
from app.engine.views import ViewDef, ViewNode, build_view, load_view_defs, resolve, walk
from app.paths import CONFIG_DIR, PRD_REF_PATH, REPORTS_DIR
from app.repo.base import FinancialsRepository

AMOUNT_TOL = 0.05
RATIO_TOL = 0.005
TARGET = 0.98
EPS = 1e-9
SHEET_ORDER = [
    "Summary", "Sub CG", "Sub Ind", "Cluster", "Client Segment", "MM", "Responsable",
    "Industry", "Evolution", "SG", "Client Detail PRD", "Missing Rev",
]  # fmt: skip
GRAND_LABELS = {"grand total", "total"}
BLANK_TEXT = "(blank)"


def load_equivalences() -> dict[str, dict[str, str]]:
    """Known label equivalences sheet-label -> Book1-label per view id (config/reconcile.yaml, K-017)."""
    import yaml

    p = CONFIG_DIR / "reconcile.yaml"
    d = yaml.safe_load(p.read_text(encoding="utf-8")) if p.exists() else {}
    return (d or {}).get("label_equivalences", {}) or {}


# ------------------------------------------------------------------ data classes
@dataclass
class Diff:
    sheet: str
    view: str
    path: tuple
    column: str
    kpi: str
    sheet_value: float | None
    engine_value: float | None
    delta: float
    row_kind: str  # grand | subtotal | row | missing-in-sheet | missing-in-engine
    cls: str = "unknown"
    note: str = ""


@dataclass
class SheetResult:
    sheet: str
    cells: int = 0
    matched: int = 0
    rows_compared: int = 0
    div0_flags: int = 0
    label_notes: list[str] = field(default_factory=list)
    unmapped_columns: set[str] = field(default_factory=set)
    diffs: list[Diff] = field(default_factory=list)
    views: list[str] = field(default_factory=list)
    order_parents: int = 0
    order_same: int = 0
    notes: list[str] = field(default_factory=list)

    @property
    def pct(self) -> float:
        return 100.0 * self.matched / self.cells if self.cells else 100.0


# ------------------------------------------------------------------ cell helpers
def _label(v: Any) -> str | None:
    """Excel cell -> pivot item label (None = blank item)."""
    if v is None:
        return None
    if isinstance(v, bool):
        return str(v)
    if isinstance(v, int | float):
        return str(int(v)) if float(v) == int(v) else str(v)
    s = str(v)
    return None if s == BLANK_TEXT else s


def _is_empty(v: Any) -> bool:
    return v is None or (isinstance(v, str) and v == "")


def _num(v: Any) -> float | None:
    return float(v) if isinstance(v, int | float) and not isinstance(v, bool) else None


def _tol(kpi: str) -> float:
    return RATIO_TOL if UNITS.get(kpi) in ("ratio", "pp") else AMOUNT_TOL


def _cf(path: tuple) -> tuple:
    return tuple(None if p is None else p.casefold() for p in path)


def _cfs(path: tuple) -> tuple:
    return tuple(None if p is None else " ".join(p.split()).casefold() for p in path)


# ------------------------------------------------------------------ PRD sheet access
def load_prd_values(prd_path: Path) -> dict[str, list[list[Any]]]:
    wb = openpyxl.load_workbook(prd_path, read_only=True, data_only=True)
    out = {}
    for name in SHEET_ORDER:
        if name in wb.sheetnames:
            out[name] = [list(r) for r in wb[name].iter_rows(values_only=True)]
    wb.close()
    return out


def _cell(grid: list[list[Any]], r: int, c: int) -> Any:
    """1-based accessor."""
    if r - 1 >= len(grid):
        return None
    row = grid[r - 1]
    return row[c - 1] if c - 1 < len(row) else None


# ------------------------------------------------------------------ pivot comparison
def _find_header(
    grid: list[list[Any]], r0: int, r1: int, c0: int, c1: int, captions: list[str], rows: list[str]
):
    want = {captions[0].strip().casefold(), rows[0].strip().casefold()}
    for r in range(r0, r1 + 1):
        for c in range(c0, c1 + 1):
            v = _cell(grid, r, c)
            if isinstance(v, str) and v.strip().casefold() in want:
                return r, c
    return None


def _index_nodes(root: ViewNode) -> tuple[dict[tuple, ViewNode], dict[tuple, ViewNode]]:
    exact, loose = {}, {}
    for n in walk(root):
        exact[_cf(n.path)] = n
        loose.setdefault(_cfs(n.path), n)
    return exact, loose


def compare_view(
    view: ViewDef, root: ViewNode, grid: list[list[Any]], res: SheetResult, alias_of: ViewDef | None = None
) -> None:
    d = alias_of or view
    n = len(d.rows)
    if view.location:
        c0, r0, c1, r1 = range_boundaries(view.location)
    else:  # alias view (Summary): whole sheet
        r0, c0, r1, c1 = 1, 1, len(grid), max((len(r) for r in grid), default=1)
    captions = view.row_captions or d.row_captions
    hit = _find_header(grid, r0, r1, c0, c1, captions, d.rows)
    if hit is None:
        res.notes.append(f"{view.id}: header row not found")
        return
    hr, first_col = hit
    level_cols = list(range(first_col, first_col + n))
    by_header: dict[str, Any] = {}
    for col in d.columns:
        by_header.setdefault(col.header.strip(), col)
    data_cols: list[tuple[int, Any]] = []
    for c in range(first_col + n, c1 + 1):
        h = _cell(grid, hr, c)
        if _is_empty(h):
            continue
        key = " ".join(str(h).split())
        key = view.column_aliases.get(key, key)
        if key in by_header:
            data_cols.append((c, by_header[key]))
        else:
            res.unmapped_columns.add(f"{view.id}:{key}")

    exact, loose = _index_nodes(root)
    equiv = load_equivalences().get(view.id, {})
    cur: list[str | None] = [None] * n
    displayed: list[tuple] = []
    seen_paths: set[tuple] = set()

    for r in range(hr + 1, r1 + 1):
        cells = [_cell(grid, r, c) for c in level_cols]
        if all(_is_empty(v) for v in cells):
            continue
        idxs = [i for i, v in enumerate(cells) if not _is_empty(v)]
        j = idxs[0]
        text0 = str(cells[j]).strip()
        kind, path = "row", None
        if len(idxs) == 1 and j == 0 and text0.casefold() in GRAND_LABELS and (text0,) not in [()]:
            if _cf((str(cells[0]),)) not in exact:
                kind, path = "grand", ()
        if path is None and len(idxs) == 1 and isinstance(cells[j], str) and cells[j].endswith(" Total"):
            base = cells[j][: -len(" Total")]
            cand = tuple(cur[:j]) + (base,)
            if _cf(tuple(cur[:j]) + (cells[j],)) not in exact and (_cf(cand) in exact or _cfs(cand) in loose):
                kind, path = "subtotal", cand
        if path is None:
            for i in idxs:
                cur[i] = _label(cells[i])
                for k in range(i + 1, n):
                    if k not in idxs:
                        cur[k] = None
            path = tuple(cur[: idxs[-1] + 1])
        node = None
        if equiv and any(p in equiv for p in path if p is not None):
            # a known equivalence wins over a same-named node (the PRD "0" is Book1 "Consumer ", K-017)
            alt = tuple(equiv.get(p, p) if p is not None else None for p in path)
            node = exact.get(_cf(alt))
            if node is not None:
                res.label_notes.append(f"{view.id}: {path} ~ {node.path} (known equivalence K-017)")
        if node is None:
            node = exact.get(_cf(path))
            if node is not None and node.path != path and path != ():
                res.label_notes.append(f"{view.id}: {path} ~ {node.path} (case)")
        if node is None:
            node = loose.get(_cfs(path))
            if node is not None:
                res.label_notes.append(f"{view.id}: {path} ~ {node.path} (whitespace)")
        res.rows_compared += 1
        if node is not None:
            seen_paths.add(node.path)
            displayed.append(node.path)
        _compare_row(view, res, grid, r, data_cols, node, path, kind)
        if kind == "grand" and r1 >= r:
            break
    # engine rows the sheet should have shown: a sibling is displayed under the same parent, or the
    # parent itself is missing from the sheet (then its children are missing too)
    max_depth = max((len(p) for p in displayed), default=0)
    shown_parents = {p[:-1] for p in displayed if len(p) > 0}
    reported: set[tuple] = set()
    for node in walk(root):  # pre-order: parents before children
        if node.path == () or node.path in seen_paths or len(node.path) > min(n, max_depth):
            continue
        parent = node.path[:-1]
        sibling_shown = parent in shown_parents and any(
            len(p) == len(node.path) and p[:-1] == parent for p in displayed
        )
        if sibling_shown or parent in reported:
            reported.add(node.path)
            _missing_in_sheet(view, res, node, data_cols)
    _order_stat(res, root, displayed)
    res.views.append(view.id)


def _compare_row(view, res, grid, r, data_cols, node, path, kind) -> None:
    for c, col in data_cols:
        v = _cell(grid, r, c)
        is_div0 = isinstance(v, str) and v.startswith("#DIV/0")
        sv = _num(v)
        if node is None:
            if sv is None and not is_div0:
                continue
            res.cells += 1
            res.diffs.append(
                Diff(
                    res.sheet, view.id, path, col.header, col.kpi, sv, None, -(sv or 0.0), "missing-in-engine"
                )
            )
            continue
        ev = node.kpis.get(col.kpi)
        if is_div0:
            res.cells += 1
            if ev is None:
                res.matched += 1
                res.div0_flags += 1
            else:
                res.diffs.append(
                    Diff(res.sheet, view.id, path, col.header, col.kpi, None, ev, ev, kind, note="#DIV/0!")
                )
            continue
        if sv is None:
            if _is_empty(v) and (ev is None or abs(ev) <= EPS):
                continue  # empty cell vs zero: nothing to compare
            res.cells += 1
            res.diffs.append(
                Diff(
                    res.sheet,
                    view.id,
                    path,
                    col.header,
                    col.kpi,
                    None,
                    ev,
                    ev or 0.0,
                    kind,
                    note="empty cell",
                )
            )
            continue
        res.cells += 1
        if ev is None:
            res.diffs.append(
                Diff(
                    res.sheet, view.id, path, col.header, col.kpi, sv, None, -sv, kind, note="engine #DIV/0!"
                )
            )
        elif abs(ev - sv) <= _tol(col.kpi) + EPS:
            res.matched += 1
        else:
            res.diffs.append(Diff(res.sheet, view.id, path, col.header, col.kpi, sv, ev, ev - sv, kind))


def _missing_in_sheet(view, res, node: ViewNode, data_cols) -> None:
    for _, col in data_cols:
        ev = node.kpis.get(col.kpi)
        if ev is None or abs(ev) <= EPS:
            continue
        res.cells += 1
        res.diffs.append(
            Diff(res.sheet, view.id, node.path, col.header, col.kpi, None, ev, ev, "missing-in-sheet")
        )


def _order_stat(res: SheetResult, root: ViewNode, displayed: list[tuple]) -> None:
    shown = {_cf(p) for p in displayed}
    for node in walk(root):
        if len(node.children) < 2:
            continue
        eng = [_cf(c.path) for c in node.children if _cf(c.path) in shown]
        sheet_order = [
            _cf(p) for p in displayed if len(p) == node.level + 1 and _cf(p)[:-1] == _cf(node.path)
        ]
        if len(eng) >= 2:
            res.order_parents += 1
            res.order_same += int(eng == sheet_order)


# ------------------------------------------------------------------ classification
def _is_additive(kpi: str) -> bool:
    return UNITS.get(kpi) in ("k$", "k€", "count")


def classify(res: SheetResult) -> None:
    """Reclassification = amounts that moved between groups (Book1 vs the version the PRD was built
    on). Three passes over unexplained additive differences, then the derived ratio cells:

    1. an equal and opposite delta in another group of the same level (pairs);
    2. several groups of the same level whose deltas net to zero (one-to-many moves);
    3. an equal and opposite delta at a different level of the same view (e.g. a group that is
       collapsed in the sheet but whose child shows the move).
    Ratio / pp cells of a row that holds a reclassified amount are derived reclassifications.
    """
    tol = 2 * AMOUNT_TOL + EPS
    todo = [d for d in res.diffs if d.cls == "unknown" and _is_additive(d.kpi)]
    # pass 1 and 2: same view / kpi / level
    pools: dict[tuple, list[Diff]] = defaultdict(list)
    for d in todo:
        pools[(d.view, d.kpi, len(d.path))].append(d)
    for items in pools.values():
        left = list(items)
        for a in list(left):
            if a not in left:
                continue
            for b in left:
                if b is not a and a.path != b.path and abs(a.delta + b.delta) <= tol:
                    a.cls = b.cls = "reclassification"
                    a.note, b.note = f"offsets {b.path}", f"offsets {a.path}"
                    left = [x for x in left if x is not a and x is not b]
                    break
        if len(left) >= 2 and abs(sum(x.delta for x in left)) <= AMOUNT_TOL * len(left):
            for x in left:
                x.cls, x.note = "reclassification", "moved between groups of this level (nets to zero)"
    # pass 3: across levels of the same view
    pools = defaultdict(list)
    for d in todo:
        if d.cls == "unknown":
            pools[(d.view, d.kpi)].append(d)
    for items in pools.values():
        left = list(items)
        for a in list(left):
            if a not in left:
                continue
            for b in left:
                if b is not a and a.path != b.path and abs(a.delta + b.delta) <= tol:
                    a.cls = b.cls = "reclassification"
                    a.note, b.note = f"offsets {b.path} (other level)", f"offsets {a.path} (other level)"
                    left = [x for x in left if x is not a and x is not b]
                    break
    reclass_rows = {(d.view, d.path) for d in res.diffs if d.cls == "reclassification"}
    for d in res.diffs:
        if d.cls == "unknown" and not _is_additive(d.kpi) and (d.view, d.path) in reclass_rows:
            d.cls, d.note = "reclassification", "derived from a reclassified amount in the same row"
    for d in res.diffs:  # ratios of ancestors above a reclassification that crosses parents
        if (
            d.cls == "unknown"
            and not _is_additive(d.kpi)
            and any(
                v == d.view and len(p) > len(d.path) and p[: len(d.path)] == d.path for v, p in reclass_rows
            )
        ):
            d.cls, d.note = "reclassification", "ancestor of a reclassified group"


# ------------------------------------------------------------------ Missing Rev (manual list)
def compare_missing_rev(fact: pd.DataFrame, grid: list[list[Any]], res: SheetResult) -> None:
    """List rows vs Book1 'Missing Revenues' rows per (Master Client #, SG); per-SG totals."""
    hdr = next((r for r in range(1, 12) if _cell(grid, r, 2) == "Qtr"), None)
    if hdr is None:
        res.notes.append("Missing Rev: header row not found")
        return
    cols = {
        " ".join(str(_cell(grid, hdr, c)).split()): c for c in range(1, 40) if _cell(grid, hdr, c) is not None
    }
    c_mc, c_sg, c_amt = cols["MC"], cols["SG"], cols["K$"]
    mr = fact[(fact["B"] == "Missing Revenues") & (fact["Missing Revenues"] != 0)]
    eng: dict[tuple, float] = defaultdict(float)
    for mc, sg, v in zip(
        mr["Master Client Level 1#"], mr["Service Group"], mr["Missing Revenues"], strict=True
    ):
        eng[(str(mc), str(sg))] += float(v)
    sheet: dict[tuple, float] = defaultdict(float)
    r = hdr + 3
    while r <= len(grid):
        amt, mc, sg = _num(_cell(grid, r, c_amt)), _label(_cell(grid, r, c_mc)), _label(_cell(grid, r, c_sg))
        if amt is not None and mc is not None:
            sheet[(mc, str(sg))] += amt
        r += 1
    res.views.append("missing-rev")
    for key in sorted(set(sheet) | set(eng)):
        res.rows_compared += 1
        sv, ev = sheet.get(key), eng.get(key)
        res.cells += 1
        if sv is not None and ev is not None and abs(sv - ev) <= AMOUNT_TOL + EPS:
            res.matched += 1
        else:
            res.diffs.append(
                Diff(
                    res.sheet,
                    "missing-rev",
                    key,
                    "K$",
                    "Missing Revenues",
                    sv,
                    ev,
                    (ev or 0) - (sv or 0),
                    "row",
                )
            )
    # per-SG totals (row hdr+2 'PRD', columns AMS..BPMS, Total) and the grand total in N2
    total_row = hdr + 2
    by_sg = mr.groupby("Service Group")["Missing Revenues"].sum()
    for c in range(c_amt + 1, c_amt + 8):
        name = _cell(grid, hdr, c)
        sv = _num(_cell(grid, total_row, c))
        if sv is None:
            continue
        ev = (
            float(mr["Missing Revenues"].sum())
            if name == "Total" or isinstance(name, float | int) and c == c_amt + 7
            else None
        )
        if name is not None and not isinstance(name, int | float) and name != "Total":
            ev = float(by_sg.get(str(name), 0.0))
        elif ev is None:
            continue
        res.cells += 1
        if abs(sv - ev) <= AMOUNT_TOL + EPS:
            res.matched += 1
        else:
            res.diffs.append(
                Diff(
                    res.sheet,
                    "missing-rev",
                    ("totals", str(name)),
                    "SG total",
                    "Missing Revenues",
                    sv,
                    ev,
                    ev - sv,
                    "subtotal",
                )
            )


# ------------------------------------------------------------------ reporting (controller view)
CAUSES: dict[str, tuple[str, str, bool]] = {
    # key -> (label, explanation, explained?)
    "reclassification": (
        "Reclasificación de importe",
        "Book1 asigna el importe a otro grupo que la versión con la que se construyó el PRD: el mismo "
        "importe, con signo contrario, aparece en otro grupo.",
        True,
    ),
    "reclassification_derived": (
        "Ratio derivado de una reclasificación",
        "Ratio, margen o cuota de una fila (o de un ancestro) cuyo importe se ha reclasificado.",
        True,
    ),
    "missing-in-sheet": (
        "Fila ausente en el PRD (sin explicar)",
        "El motor tiene la fila y el PRD no la muestra; no hay un importe compensatorio.",
        False,
    ),
    "missing-in-engine": (
        "Fila ausente en el motor (sin explicar)",
        "El PRD muestra la fila y el motor no la tiene.",
        False,
    ),
    "unknown": (
        "Sin explicar",
        "Diferencia sin importe compensatorio en otro grupo: hay que revisarla.",
        False,
    ),
}


def cause_key(cls: str, note: str, row_kind: str) -> str:
    """Stable cause bucket of one difference (reporting only; matching and classification are untouched)."""
    if cls == "reclassification":
        return "reclassification_derived" if note.startswith(("derived", "ancestor")) else "reclassification"
    if row_kind in ("missing-in-sheet", "missing-in-engine"):
        return row_kind
    return "unknown"


def summarise_diffs(diffs: list[dict[str, Any]]) -> dict[str, Any]:
    """Per-sheet reading of the difference list: counts and delta per cause, and the verdict.

    Delta is summed only for amount KPIs, per unit (k$ / k€ never mixed): ``abs`` = sum of |delta| (size of
    the moves), ``net`` = signed sum (a pure reclassification nets to ~0). Ratios are counted, not summed.
    Verdict: ``ok`` (no differences) | ``explicado`` (every difference has a cause) | ``sin_explicar``.
    """
    by: dict[str, dict[str, Any]] = {}
    for d in diffs:
        key = cause_key(d.get("class", "unknown"), d.get("note", ""), d.get("row_kind", ""))
        c = by.setdefault(key, {"count": 0, "abs": defaultdict(float), "net": defaultdict(float)})
        c["count"] += 1
        unit = UNITS.get(d.get("kpi", ""))
        if unit in ("k$", "k€"):
            c["abs"][unit] += abs(d["delta"])
            c["net"][unit] += d["delta"]
    causes = []
    for key, (label, why, explained) in CAUSES.items():
        if key not in by:
            continue
        c = by[key]
        causes.append(
            {
                "key": key, "label": label, "explanation": why, "explained": explained, "count": c["count"],
                "abs_delta": {u: round(v, 2) for u, v in c["abs"].items()},
                "net_delta": {u: round(v, 2) for u, v in c["net"].items()},
            }
        )  # fmt: skip
    unexplained = sum(c["count"] for c in causes if not c["explained"])
    n = len(diffs)
    verdict = "ok" if n == 0 else "sin_explicar" if unexplained else "explicado"
    return {"explained": n - unexplained, "unexplained": unexplained, "causes": causes, "verdict": verdict}


def explained_pct(cells: int, matched: int, diffs: list[dict[str, Any]]) -> float | None:
    """% of cells that match or whose difference has a cause (never replaces the matching %)."""
    if not cells:
        return None
    explained = sum(1 for d in diffs if cause_key(d["class"], d.get("note", ""), d["row_kind"]) in _EXPLAINED)
    return 100.0 * (matched + explained) / cells


_EXPLAINED = {k for k, v in CAUSES.items() if v[2]}


def root_cause_text(report: dict[str, Any]) -> str | None:
    """One sentence on where the explained differences come from, from the PRD-cache diagnosis if present."""
    diag = (report.get("cache_diagnosis") or {}).get("dimension_diffs") or []
    dims: dict[str, int] = defaultdict(int)
    for r in diag:
        if r["dimension"] in ("MM-Cluster", "Cluster"):
            dims[r["dimension"]] += int(r["rows"])
    if not dims:
        return None
    listed = ", ".join(f"{k} ({v} filas)" for k, v in sorted(dims.items()))
    return (
        "Origen: Book1 y las filas con las que se construyó el PRD clasifican distinto " + listed
        + "; con esas columnas tomadas del PRD, MM y Cluster reproducen al 100 %."
    )  # fmt: skip


# ------------------------------------------------------------------ orchestration
def reconcile(
    repo: FinancialsRepository,
    prd_path: Path = PRD_REF_PATH,
    sheets: list[str] | None = None,
    load_id: str | None = None,
    align_cache_fields: list[str] | None = None,
    diagnose_cache: bool = False,
) -> dict[str, Any]:
    fact = repo.get_fact(load_id)
    if align_cache_fields:  # diagnostic: take these classification columns from the PRD's own cache
        from app.engine.prd_cache import align_with_cache, read_cache_dimensions

        fact = align_with_cache(fact, read_cache_dimensions(prd_path, align_cache_fields), align_cache_fields)
    manifest = repo.get_manifest(load_id)
    defs = load_view_defs()
    values = load_prd_values(prd_path)
    wanted = sheets or SHEET_ORDER
    results: dict[str, SheetResult] = {}
    for sheet in wanted:
        if sheet not in values:
            raise SystemExit(f"Sheet {sheet!r} not found in the reference PRD")
        res = SheetResult(sheet)
        if sheet == "Missing Rev":
            compare_missing_rev(fact, values[sheet], res)
        else:
            for v in (d for d in defs.values() if d.sheet == sheet):
                src = resolve(v, defs)
                # repository aggregate queries (SQL or pandas); the cache-aligned diagnostic frame stays in memory
                root = build_view(fact if align_cache_fields else repo, v, defs=defs, load_id=load_id)
                compare_view(v, root, values[sheet], res, alias_of=src if v.source_view else None)
        classify(res)
        results[sheet] = res
    report = _to_report(results, manifest, prd_path)
    if diagnose_cache:
        from app.engine.prd_cache import diagnose_dimension_diffs, measures_differing, read_cache_dimensions
        from app.ingest.schema import load_schema

        sc = load_schema()
        dims = [d for d in sc.dimensions if d != "Client Group"]
        cache = read_cache_dimensions(prd_path, [*dims, *sc.metrics])
        report["cache_diagnosis"] = {
            "measures_checked": len(sc.metrics),
            "measures_differing": measures_differing(fact, cache, sc.metrics),
            "dimensions_checked": len(dims),
            "dimension_diffs": diagnose_dimension_diffs(fact, cache, dims),
        }
        report["root_cause"] = root_cause_text(report)
    return report


def _to_report(results: dict[str, SheetResult], manifest: dict[str, Any], prd_path: Path) -> dict[str, Any]:
    sheets = []
    for name, r in results.items():
        classes: dict[str, int] = defaultdict(int)
        for d in r.diffs:
            classes[d.cls] += 1
        if r.label_notes:
            classes["label"] = len(set(r.label_notes))  # rows matched through a label variant
        diffs_json = [
            {
                "view": d.view, "path": list(d.path), "column": d.column, "kpi": d.kpi,
                "sheet_value": d.sheet_value, "engine_value": d.engine_value,
                "delta": round(d.delta, 4), "row_kind": d.row_kind, "class": d.cls, "note": d.note,
            }
            for d in r.diffs
        ]  # fmt: skip
        sheets.append(
            {
                **summarise_diffs(diffs_json),
                "sheet": name,
                "views": r.views,
                "cells_compared": r.cells,
                "cells_matched": r.matched,
                "pct": round(r.pct, 3),
                "meets_target": r.pct >= TARGET * 100,
                "diff_classes": dict(classes),
                "rows_compared": r.rows_compared,
                "div0_dq_flags": r.div0_flags,
                "label_differences": sorted(set(r.label_notes)),
                "unmapped_columns": sorted(r.unmapped_columns),
                "order_parents_same": f"{r.order_same}/{r.order_parents}",
                "notes": r.notes,
                "diffs": diffs_json,
            }
        )  # fmt: skip
    cells = sum(s["cells_compared"] for s in sheets)
    matched = sum(s["cells_matched"] for s in sheets)
    return {
        "load": {k: manifest.get(k) for k in ("load_id", "sha256", "period", "rows")},
        "reference": prd_path.name,
        "tolerance": {"amount": AMOUNT_TOL, "ratio": RATIO_TOL},
        "target_pct": TARGET * 100,
        "total": {"cells_compared": cells, "cells_matched": matched, "pct": round(100 * matched / cells, 3) if cells else 100.0},
        "sheets": sheets,
    }  # fmt: skip


def render_markdown(rep: dict[str, Any], max_diffs: int = 12) -> str:
    L = ["# Reconciliation report", ""]
    L.append(
        f"Load `{rep['load']['load_id']}` ({rep['load']['period']}, {rep['load']['rows']} rows) vs `{rep['reference']}`."
    )
    L.append(
        f"Tolerance: {rep['tolerance']['amount']} amounts, {rep['tolerance']['ratio']} ratios. Target {rep['target_pct']:.0f}% per sheet."
    )
    L += [
        "",
        "| Sheet | Cells | Matched | % | Target | Diff classes | #DIV/0! flags |",
        "|---|---:|---:|---:|:--:|---|---:|",
    ]
    for s in rep["sheets"]:
        cls = ", ".join(f"{k}: {v}" for k, v in sorted(s["diff_classes"].items())) or "-"
        L.append(
            f"| {s['sheet']} | {s['cells_compared']} | {s['cells_matched']} | {s['pct']:.2f} | "
            f"{'OK' if s['meets_target'] else 'BELOW'} | {cls} | {s['div0_dq_flags']} |"
        )
    t = rep["total"]
    L.append(f"| **Total** | {t['cells_compared']} | {t['cells_matched']} | {t['pct']:.2f} | | | |")
    for s in rep["sheets"]:
        if not (s["diffs"] or s["label_differences"] or s["notes"] or s["unmapped_columns"]):
            continue
        L += ["", f"## {s['sheet']}", ""]
        for n in s["notes"]:
            L.append(f"- NOTE: {n}")
        for ln in s["label_differences"][:6]:
            L.append(f"- [label] {ln}")
        if len(s["label_differences"]) > 6:
            L.append(f"- ... {len(s['label_differences']) - 6} more label differences")
        if s["unmapped_columns"]:
            L.append(f"- Sheet columns without engine definition: {', '.join(s['unmapped_columns'][:8])}")
        L.append(
            f"- Order of children identical to the sheet in {s['order_parents_same']} groups (informational)"
        )
        for d in s["diffs"][:max_diffs]:
            L.append(
                f"- [{d['class']}] {d['view']} {tuple(d['path'])} / {d['column']}: sheet={d['sheet_value']} "
                f"engine={d['engine_value']} delta={d['delta']} {d['note']}"
            )
        if len(s["diffs"]) > max_diffs:
            L.append(f"- ... {len(s['diffs']) - max_diffs} more (see reconciliation.json)")
    diag_all = rep.get("cache_diagnosis")
    diag = None if diag_all is None else diag_all["dimension_diffs"]
    if diag is not None:
        L += ["", "## Root cause: Book1 vs the rows the PRD was built on (pivot cache)", ""]
        L.append(
            f"{diag_all['measures_checked']} measures compared row by row with the PRD cache: "
            f"{len(diag_all['measures_differing'])} differ. Of {diag_all['dimensions_checked']} classification "
            "columns only the ones below differ. Taking MM-Cluster and Cluster from the PRD cache reproduces "
            "MM and Cluster at 100% (`--align-cache MM-Cluster Cluster`)."
        )
        L += [
            "",
            "| Dimension | PRD label | Book1 label | Rows | Sales | Revenue |",
            "|---|---|---|---:|---:|---:|",
        ]
        for r in diag:
            L.append(
                f"| {r['dimension']} | {r['prd_label']!r} | {r['book1_label']!r} | {r['rows']} | {r['sales']} | {r['revenue']} |"
            )
    return "\n".join(L) + "\n"


def main(argv: list[str] | None = None) -> int:
    from app.ingest.pipeline import ingest_book1
    from app.paths import BOOK1_PATH
    from app.repo.parquet import ParquetRepository

    ap = argparse.ArgumentParser(description="Reconcile engine vs reference PRD")
    ap.add_argument("--sheet", action="append", help="sheet name (repeatable); default all 12")
    ap.add_argument("--prd", type=Path, default=PRD_REF_PATH)
    ap.add_argument("--load-id", default=None)
    ap.add_argument("--out", type=Path, default=REPORTS_DIR)
    ap.add_argument("--no-diagnosis", action="store_true", help="skip the PRD-cache row diagnosis (faster)")
    ap.add_argument(
        "--align-cache",
        nargs="+",
        metavar="DIM",
        help="diagnostic: replace these dimensions by the PRD cache labels (e.g. MM-Cluster Cluster)",
    )
    a = ap.parse_args(argv)
    repo = ParquetRepository()
    if repo.current_load_id() is None:
        print("No load found: ingesting Book1 first", file=sys.stderr)
        repo.save_load(ingest_book1(BOOK1_PATH))
    rep = reconcile(
        repo, a.prd, a.sheet, a.load_id, a.align_cache, diagnose_cache=not a.sheet and not a.no_diagnosis
    )
    for s in rep["sheets"]:
        flag = "OK   " if s["meets_target"] else "BELOW"
        print(
            f"{flag} {s['sheet']:<18} {s['cells_matched']:>6}/{s['cells_compared']:<6} {s['pct']:7.2f}%  {s['diff_classes']}"
        )
    t = rep["total"]
    print(f"TOTAL {t['cells_matched']}/{t['cells_compared']} {t['pct']:.2f}%")
    if not a.sheet and not a.align_cache:
        a.out.mkdir(parents=True, exist_ok=True)
        (a.out / "reconciliation.json").write_text(
            json.dumps(rep, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        (a.out / "reconciliation.md").write_text(render_markdown(rep), encoding="utf-8")
        print(f"reports written to {a.out}")
    return 0 if all(s["meets_target"] for s in rep["sheets"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
