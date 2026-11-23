"""Diagnostic reader of the reference PRD's pivot cache records (the rows the PRD was built on).

The unlocked PRD keeps the cache records of its pivots (``pivotCacheRecords*.xml``): the exact rows
Excel aggregated. Comparing them with Book1 explains reconciliation differences row by row (which
classification columns differ between Book1 and the PRD version). Used only for diagnosis, never
for the numbers the portal shows.

TRACE: REQ FR-04 (TDS §5.4); TASK T1-reconcile; K-002, K-017
"""

from __future__ import annotations

import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

import pandas as pd

NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
CACHE_DEF = "xl/pivotCache/pivotCacheDefinition1.xml"
CACHE_REC = "xl/pivotCache/pivotCacheRecords1.xml"


def read_cache_dimensions(
    prd_path: Path, fields: list[str], keep_client_group: str = "SPP PRD"
) -> pd.DataFrame:
    """Rows of the cache (only ``keep_client_group``); fields are addressed by normalised name."""
    with zipfile.ZipFile(prd_path) as z:
        root = ET.fromstring(z.read(CACHE_DEF))
        defs = []
        for cf in root.find(NS + "cacheFields"):
            si = cf.find(NS + "sharedItems")
            items = [] if si is None else [None if it.tag == NS + "m" else it.get("v") for it in si]
            # '_x000a_' is Excel's escape of a newline in a header ("CTD\nRev")
            defs.append((" ".join(cf.get("name").replace("_x000a_", " ").split()), items))
        idx = {f: next(i for i, d in enumerate(defs) if d[0] == f) for f in [*fields, "Client Group"]}
        rows = []
        with z.open(CACHE_REC) as fh:
            for _, el in ET.iterparse(fh):
                if el.tag != NS + "r":
                    continue
                ch = list(el)
                rec = {}
                for f, i in idx.items():
                    c = ch[i]
                    if c.tag == NS + "x":
                        rec[f] = defs[i][1][int(c.get("v"))]
                    else:
                        rec[f] = None if c.tag == NS + "m" else c.get("v")
                if rec["Client Group"] == keep_client_group:
                    rows.append(rec)
                el.clear()
    return pd.DataFrame(rows).drop(columns=["Client Group"]).reset_index(drop=True)


def align_with_cache(fact: pd.DataFrame, cache: pd.DataFrame, fields: list[str]) -> pd.DataFrame:
    """Copy of ``fact`` where ``fields`` take the PRD cache's labels (row-aligned; asserts the row
    count matches). Raw columns are overwritten too so ``match: raw`` views see the PRD labels."""
    if len(cache) != len(fact):
        raise ValueError(f"cache rows {len(cache)} != fact rows {len(fact)}")
    out = fact.reset_index(drop=True).copy()
    for f in fields:
        lab = cache[f].map(lambda v: None if v in (None, "") else (str(int(float(v))) if _is_int(v) else v))
        out[f] = lab.astype("str")
        out[f + "_raw"] = lab.astype("str")
    return out


def _is_int(v: str) -> bool:
    try:
        return float(v) == int(float(v))
    except ValueError:
        return False


def _norm_label(v: object) -> str | None:
    if v is None or (isinstance(v, float) and v != v):
        return None
    s = str(v)
    if s == "":
        return None
    return str(int(float(s))) if _is_int(s) else s


def diagnose_dimension_diffs(fact: pd.DataFrame, cache: pd.DataFrame, dims: list[str]) -> list[dict]:
    """Row-level differences of classification columns between Book1 and the PRD cache, grouped as
    (dimension, PRD label -> Book1 label) with the Sales / Revenue they carry."""
    if len(cache) != len(fact):
        raise ValueError(f"cache rows {len(cache)} != fact rows {len(fact)}")
    fact = fact.reset_index(drop=True)
    out: list[dict] = []
    for d in dims:
        book = (fact[d + "_raw"] if d + "_raw" in fact.columns else fact[d]).map(_norm_label)
        prd = cache[d].map(_norm_label)
        diff = (book.fillna("\0") != prd.fillna("\0")) & ~(
            book.fillna("\0").str.casefold() == prd.fillna("\0").str.casefold()
        )
        if not diff.any():
            continue
        t = pd.DataFrame(
            {
                "prd": prd[diff],
                "book1": book[diff],
                "Sales": fact["Sales"][diff],
                "Revenue": fact["Revenue"][diff],
            }
        )
        for (p, b), g in t.groupby(["prd", "book1"], dropna=False):
            out.append(
                {
                    "dimension": d,
                    "prd_label": None if pd.isna(p) else p,
                    "book1_label": None if pd.isna(b) else b,
                    "rows": int(len(g)),
                    "sales": round(float(g["Sales"].sum()), 2),
                    "revenue": round(float(g["Revenue"].sum()), 2),
                }
            )
    return sorted(out, key=lambda r: (r["dimension"], -r["rows"]))


def measures_differing(fact: pd.DataFrame, cache: pd.DataFrame, measures: list[str]) -> dict[str, int]:
    """Number of rows where a measure differs between Book1 and the PRD cache (> 1e-6)."""
    out = {}
    for m in measures:
        x = pd.to_numeric(cache[m], errors="coerce").fillna(0.0).reset_index(drop=True)
        y = fact[m].fillna(0.0).reset_index(drop=True)
        n = int(((x - y).abs() > 1e-6).sum())
        if n:
            out[m] = n
    return out
