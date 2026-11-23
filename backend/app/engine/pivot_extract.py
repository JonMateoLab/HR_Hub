"""Extractor of PivotTable definitions from the (unlocked) reference PRD -> config/views/*.yaml.

Reads the OOXML parts directly (zip) so it never needs Excel. For every ``pivotTable*.xml`` it
records sheet, location, row fields (with captions), page filters (selection + hidden items),
hidden row items, sort order and data fields (displayed name -> KPI key).

Page-field selections (``pageField@item``) point at ``pivotField.items[i].x`` which in turn
points at ``cacheField.sharedItems`` — a double hop. Reading sharedItems directly gives wrong
filters (MM would read "G2K" instead of "MM-PRD"); see TDS §5.1.

CLI: ``uv run python -m app.engine.pivot_extract [--prd PATH] [--out config/views]``

TRACE: REQ FR-03 (TDS §5.1); TASK T1-extractor; K-010, K-011, K-014, K-018, K-021
"""

from __future__ import annotations

import argparse
import posixpath
import re
import zipfile
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

import openpyxl
import yaml
from openpyxl.utils.cell import range_boundaries

from app.engine.kpis import KPI_BY_KEY, canonical_kpi_key
from app.paths import PRD_REF_PATH, VIEWS_DIR

NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
PKG_REL = "{http://schemas.openxmlformats.org/package/2006/relationships}Relationship"


def _xml(z: zipfile.ZipFile, name: str) -> ET.Element:
    return ET.fromstring(z.read(name))


def _rels(z: zipfile.ZipFile, part: str) -> dict[str, str]:
    """rel id -> normalised target path for the rels of ``part``."""
    d, base = posixpath.split(part)
    rp = posixpath.join(d, "_rels", base + ".rels")
    if rp not in z.namelist():
        return {}
    out = {}
    for r in _xml(z, rp).iter("{http://schemas.openxmlformats.org/package/2006/relationships}Relationship"):
        out[r.get("Id")] = posixpath.normpath(posixpath.join(d, r.get("Target")))
    return out


def _cache_fields(z: zipfile.ZipFile, part: str) -> list[dict[str, Any]]:
    root = _xml(z, part)
    fields = []
    for cf in root.find("m:cacheFields", NS):
        si = cf.find("m:sharedItems", NS)
        items: list[str | None] = []
        if si is not None:
            for it in si:
                tag = it.tag.split("}")[1]
                items.append(None if tag == "m" else it.get("v"))
        fields.append({"name": cf.get("name"), "items": items, "formula": cf.get("formula")})
    return fields


def _lab(F: list[dict[str, Any]], fi: int, x: int) -> str | None:
    items = F[fi]["items"]
    return items[x] if x < len(items) else None


def _blank_to_none(v: str | None) -> str | None:
    return None if v in (None, "") else v


def _sheet_names(z: zipfile.ZipFile) -> dict[str, str]:
    """worksheet part -> sheet name."""
    wb = _xml(z, "xl/workbook.xml")
    rels = _rels(z, "xl/workbook.xml")
    return {rels[s.get(REL)]: s.get("name") for s in wb.find("m:sheets", NS)}


def _pivot_to_sheet(z: zipfile.ZipFile, sheets: dict[str, str]) -> dict[str, str]:
    out = {}
    for part, name in sheets.items():
        for target in _rels(z, part).values():
            if "pivotTables/pivotTable" in target:
                out[target] = name
    return out


def _sheet_grid(path: Path, sheet: str, max_row: int = 40) -> list[list[Any]]:
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb[sheet]
    return [list(r) for r in ws.iter_rows(max_row=max_row, values_only=True)]


def _label_near(grid: list[list[Any]], row: int, c0: int, c1: int) -> str | None:
    """Block label on ``row`` (1-based): a cell inside [c0, c1] (1-based), else nearest to the left."""
    r = grid[row - 1] if row - 1 < len(grid) else []
    for c in range(c0, c1 + 1):
        if c - 1 < len(r) and r[c - 1] not in (None, ""):
            return str(r[c - 1]).strip()
    for c in range(c0 - 1, 0, -1):
        if c - 1 < len(r) and r[c - 1] not in (None, ""):
            return str(r[c - 1]).strip()
    return None


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def _parse_pivot(z: zipfile.ZipFile, part: str, caches: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    root = _xml(z, part)
    cid = root.get("cacheId")
    F = caches[cid]
    pfs = root.find("m:pivotFields", NS)

    def visible_hidden(fi: int) -> list[str | None]:
        its = pfs[fi].find("m:items", NS)
        out: list[str | None] = []
        if its is not None:
            for it in its:
                if it.get("h") == "1" and it.get("x") is not None:
                    out.append(_blank_to_none(_lab(F, fi, int(it.get("x")))))
        return out

    def visible(fi: int) -> list[str | None]:
        hid = {h for h in visible_hidden(fi)}
        seen: list[str | None] = []
        for v in F[fi]["items"]:
            v = _blank_to_none(v)
            if v not in hid and v not in seen:
                seen.append(v)
        return seen

    datafields = []
    for d in root.find("m:dataFields", NS):
        fld = F[int(d.get("fld"))]["name"]
        key = canonical_kpi_key(fld)
        agg = d.get("subtotal", "sum")
        if agg == "count":
            key = "Count of Portfolio" if canonical_kpi_key(fld) == "Portfolio" else key
        datafields.append(
            {"header": " ".join(d.get("name").replace("_x000a_", " ").split()), "kpi": key, "agg": agg}
        )

    rows, captions, subtotals, sorts, hidden_rows = [], [], [], [], {}
    for rf in root.find("m:rowFields", NS):
        fi = int(rf.get("x"))
        pf = pfs[fi]
        rows.append(F[fi]["name"])
        captions.append((pf.get("name") or F[fi]["name"]).strip())
        subtotals.append(pf.get("defaultSubtotal", "1") != "0")
        st = pf.get("sortType")
        by = None
        scope = pf.find("m:autoSortScope/m:pivotArea/m:references/m:reference/m:x", NS)
        if st in ("ascending", "descending"):
            if scope is not None:
                by = datafields[int(scope.get("v"))]["kpi"]
            sorts.append({"by": by or "label", "order": st})
        else:
            sorts.append(None)
        hid = visible_hidden(fi)
        if hid:
            hidden_rows[F[fi]["name"]] = hid

    filters: dict[str, Any] = {}
    pages = root.find("m:pageFields", NS)
    for p in pages if pages is not None else []:
        fi = int(p.get("fld"))
        name = F[fi]["name"]
        item = p.get("item")
        if item is not None:
            its = pfs[fi].find("m:items", NS)
            x = int(its[int(item)].get("x")) if its is not None else int(item)  # double hop
            filters[name] = {"include": [_blank_to_none(_lab(F, fi, x))]}
        else:
            hid = visible_hidden(fi)
            if hid:
                filters[name] = {"exclude": hid}

    loc = root.find("m:location", NS).get("ref")
    return {
        "pivot": {"part": part.split("/")[-1], "name": root.get("name"), "cache_id": int(cid)},
        "location": loc,
        "match": "raw",
        "rows": rows,
        "row_captions": captions,
        "subtotals": subtotals,
        "sort": sorts,
        "filters": filters,
        "hidden_row_items": hidden_rows,
        "columns": datafields,
        "grand_total": root.get("rowGrandTotals", "1") != "0",
        "_visible_fn": visible,
        "_row_idx": [int(rf.get("x")) for rf in root.find("m:rowFields", NS)],
    }


def extract_views(prd_path: Path) -> list[dict[str, Any]]:
    """All views (one per pivot, plus the Summary alias) as plain dicts, ordered by pivot part."""
    with zipfile.ZipFile(prd_path) as z:
        wb = _xml(z, "xl/workbook.xml")
        wbrels = _rels(z, "xl/workbook.xml")
        caches = {
            pc.get("cacheId"): _cache_fields(z, wbrels[pc.get(REL)]) for pc in wb.find("m:pivotCaches", NS)
        }
        sheets = _sheet_names(z)
        pv2sheet = _pivot_to_sheet(z, sheets)
        parts = sorted(
            (n for n in z.namelist() if re.fullmatch(r"xl/pivotTables/pivotTable\d+\.xml", n)),
            key=lambda n: int(re.findall(r"\d+", n)[-1]),
        )
        parsed = []
        for part in parts:
            v = _parse_pivot(z, part, caches)
            v["sheet"] = pv2sheet[part]
            parsed.append(v)

    grids: dict[str, list[list[Any]]] = {}
    out: list[dict[str, Any]] = []
    used: set[str] = set()
    for v in parsed:
        sheet = v["sheet"]
        c0, r0, c1, r1 = range_boundaries(v["location"])
        if sheet in ("Responsable", "SG") and sheet not in grids:
            grids[sheet] = _sheet_grid(prd_path, sheet)
        if sheet == "Responsable":
            code = _label_near(grids[sheet], 5, c0, c1) or f"block{len(used) + 1}"
            vid = f"responsable-{_slug(code)}"
            v["block"] = code
            # Responsable = visible Sub-Ind include list (K-018), not a hide list.
            sub_idx = v["rows"].index("Sub-Ind")
            vis = v["_visible_fn"](v["_row_idx"][sub_idx])
            v["hidden_row_items"].pop("Sub-Ind", None)
            v["filters"]["Sub-Ind"] = {"include": vis}
        elif sheet == "SG":
            period = (_label_near(grids[sheet], 1, c0, c1) or "").lower()
            kind = "country" if v["rows"] == ["Country/ Location"] else "sg"
            vid = f"sg-{period}" if kind == "sg" else f"sg-country-{period}"
            v["block"] = period.upper()
        else:
            vid = _slug(sheet)
        base, n = vid, 2
        while vid in used:
            vid, n = f"{base}-{n}", n + 1
        used.add(vid)
        v = {k: x for k, x in v.items() if not k.startswith("_")}
        out.append({"id": vid, **v})
        _check_kpis(out[-1])

    out.append(
        {
            "id": "summary",
            "sheet": "Summary",
            "source_view": "sg-ytd",
            "note": "Summary is not a pivot: cell references to the SG YTD block (pivotTable17) (K-021)",
            "row_captions": ["Serv. Dim.", "SG"],
            "match_labels": "casefold",
            # Summary headers that differ from the SG YTD block it references (K-015: the B/(W)
            # Plan columns are the *Operations* ones)
            "column_aliases": SUMMARY_COLUMN_ALIASES,
        }
    )
    return out


SUMMARY_COLUMN_ALIASES = {
    "Sales B/(W) Plan": "Sales B/(W) Plan Operations",
    "Rev B/(W) Plan": "Revenue B/(W) Plan Operations",
    "Miss. Rev": "Missing Revenues",
    "Rev Total (Incl. MRs)": "Rev Total (Incl. Missing Rev)",
    "Rev GILC% (MRs incl)": "Rev GILC% (Missing Rev incl)",
    "CCI% (incl. MRs)": "CCI% (incl. Missing Rev)",
}


def _check_kpis(view: dict[str, Any]) -> None:
    unknown = [c["kpi"] for c in view["columns"] if c["kpi"] not in KPI_BY_KEY]
    if unknown:
        raise ValueError(f"{view['id']}: data fields without a KPI definition: {unknown}")


def write_views(views: list[dict[str, Any]], out_dir: Path) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    header = (
        "# GENERATED by app.engine.pivot_extract from the reference PRD (do not edit by hand;\n"
        "# regenerate when the reference PRD changes and review the diff). TDS §5.1.\n"
    )
    paths = []
    for v in views:
        p = out_dir / f"{v['id']}.yaml"
        p.write_text(
            header + yaml.safe_dump(v, sort_keys=False, allow_unicode=True, width=120), encoding="utf-8"
        )
        paths.append(p)
    # drop stale generated files
    for old in out_dir.glob("*.yaml"):
        if old not in paths:
            old.unlink()
    return paths


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--prd", type=Path, default=PRD_REF_PATH)
    ap.add_argument("--out", type=Path, default=VIEWS_DIR)
    a = ap.parse_args(argv)
    views = extract_views(a.prd)
    paths = write_views(views, a.out)
    print(f"{len(paths)} view definitions written to {a.out}")
    for v in views:
        where = v.get("location") or f"(alias of {v.get('source_view')})"
        print(f"  {v['id']:<22} sheet={v['sheet']:<18} {where}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
