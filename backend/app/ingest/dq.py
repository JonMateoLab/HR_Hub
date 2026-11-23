"""Data-quality report: the five checks of TDS §4.

1. Dimensions with 0 / blank and their impact on Sales / Revenue / Plan.
2. Alias families (case / whitespace variants of the same label).
3. Undefined KPIs (denominator 0 with numerator != 0; |GILC| > 10 -> "GILC no significativo").
4. Rows with Month / Quarter = 0.
5. Coherence of B/(W) Plan standard vs Operations (K-015).

TRACE: REQ FR-02, FR-10; TASK T1-ingest; K-003, K-004, K-007, K-008, K-015
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

import pandas as pd

from app.ingest.normalise import RAW_SUFFIX, stringify_label

IMPACT_COLS = ["Sales", "Revenue", "Sales Plan", "Revenue Plan"]
GILC_LIMIT = 10.0
MMB = "MMB"
KPI_DIMS = ["Sub-CG", "Master Client Level 1 Name"]


def _f(x: float) -> float:
    return round(float(x), 2)


def _impact(df: pd.DataFrame) -> dict[str, float]:
    return {c: _f(df[c].sum()) for c in IMPACT_COLS}


def check_empty_dimensions(fact: pd.DataFrame, dimensions: list[str]) -> list[dict[str, Any]]:
    out = []
    mmb = fact[fact["B"] == MMB]
    for d in dimensions:
        lab = mmb[d]
        mask_zero = lab == "0"
        mask_blank = lab.isna()
        if not (mask_zero.any() or mask_blank.any()):
            continue
        out.append(
            {
                "dimension": d,
                "rows_zero": int(mask_zero.sum()),
                "rows_blank": int(mask_blank.sum()),
                "impact_zero": _impact(mmb[mask_zero]),
                "impact_blank": _impact(mmb[mask_blank]),
            }
        )
    return out


CATEGORICAL_MAX_UNIQUE = 100  # free-text columns (contract names...) are counted, not listed


def check_alias_families(fact: pd.DataFrame, dimensions: list[str]) -> list[dict[str, Any]]:
    """One entry per dimension with variants. Categorical dimensions list the families;
    free-text dimensions (> 100 distinct labels) only report how many families they hold."""
    out = []
    for d in dimensions:
        col = d + RAW_SUFFIX if d + RAW_SUFFIX in fact.columns else d
        labels = [str(v) for v in fact[col].dropna().unique() if v != ""]
        fam: dict[str, set[str]] = defaultdict(set)
        for v in labels:
            fam[" ".join(v.split()).casefold()].add(v)
        hits = {
            k: sorted(v) for k, v in fam.items() if len(v) > 1 or any(x != " ".join(x.split()) for x in v)
        }
        if not hits:
            continue
        entry: dict[str, Any] = {
            "dimension": d,
            "families": len(hits),
            "free_text": len(labels) > CATEGORICAL_MAX_UNIQUE,
        }
        if not entry["free_text"]:
            entry["detail"] = [{"key": k, "variants": v} for k, v in sorted(hits.items())]
        out.append(entry)
    return out


def check_undefined_kpis(fact: pd.DataFrame) -> dict[str, Any]:
    """Evaluated per (Sub-CG, Master Client) node on MMB rows (the level the PRD shows)."""
    mmb = fact[fact["B"] == MMB]
    cols = [
        "Revenue",
        "Revenue Prior Year",
        "Revenue Restated",
        "Sales Prior Year",
        "Sales Restated",
        "Contract CI",
    ]
    g = mmb.groupby(KPI_DIMS, dropna=False)[cols].sum().reset_index()
    flags: list[dict[str, Any]] = []

    def add(kind: str, mask: pd.Series) -> None:
        for _, r in g[mask].iterrows():
            flags.append({"kind": kind, "node": [stringify_label(r[k]) for k in KPI_DIMS]})

    add("CCI% sin Revenue (Rev=0, CCI!=0)", (g["Revenue"] == 0) & (g["Contract CI"] != 0))
    add(
        "Rev GILC% sin PY (RevPY=0, Restated!=0)",
        (g["Revenue Prior Year"] == 0) & (g["Revenue Restated"] != 0),
    )
    add(
        "Sales GILC% sin PY (SalesPY=0, Restated!=0)",
        (g["Sales Prior Year"] == 0) & (g["Sales Restated"] != 0),
    )
    py = g["Revenue Prior Year"]
    with_py = g[py != 0]
    rev_gilc = with_py["Revenue Restated"] / with_py["Revenue Prior Year"] - 1
    add("GILC no significativo (|Rev GILC| > 10)", g.index.isin(with_py[rev_gilc.abs() > GILC_LIMIT].index))
    spy = g["Sales Prior Year"]
    with_spy = g[spy != 0]
    s_gilc = with_spy["Sales Restated"] / with_spy["Sales Prior Year"] - 1
    add("GILC no significativo (|Sales GILC| > 10)", g.index.isin(with_spy[s_gilc.abs() > GILC_LIMIT].index))
    by_kind: dict[str, int] = defaultdict(int)
    for f in flags:
        by_kind[f["kind"]] += 1
    return {
        "nodes_evaluated": int(len(g)),
        "total_flags": len(flags),
        "by_kind": dict(by_kind),
        "flags": flags,
    }


def check_zero_period(fact: pd.DataFrame) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for col in ("Month", "Quarter"):
        mask = (fact[col] == "0") | fact[col].isna()
        out[col] = {
            "rows": int(mask.sum()),
            "by_source": {str(k): int(v) for k, v in fact[mask].groupby("B", dropna=False).size().items()},
            "impact": _impact(fact[mask]),
        }
    return out


def check_bw_coherence(fact: pd.DataFrame) -> dict[str, Any]:
    mmb = fact[fact["B"] == MMB]
    pairs = [
        ("Revenue B/(W) Plan", "Revenue B/(W) Plan Operations"),
        ("Sales B/(W) Plan", "Sales B/(W) Plan Operations"),
    ]
    out: dict[str, Any] = {}
    for std, ops in pairs:
        s, o = float(mmb[std].sum()), float(mmb[ops].sum())
        g = mmb.groupby("Sub-CG", dropna=False)[[std, ops]].sum()
        diff = (g[std] - g[ops]).abs()
        out[std] = {
            "standard": _f(s),
            "operations": _f(o),
            "delta": _f(s - o),
            "sub_cg_with_delta_gt_0_05": int((diff > 0.05).sum()),
        }
    return out


def detect_period(fact: pd.DataFrame) -> dict[str, str | None]:
    def mode(col: str) -> str | None:
        s = fact[col][fact[col] != "0"].dropna()
        return None if s.empty else str(s.value_counts().idxmax())

    return {"quarter": mode("Quarter"), "month": mode("Month")}


def build_dq_report(fact: pd.DataFrame, dimensions: list[str]) -> dict[str, Any]:
    undefined = check_undefined_kpis(fact)
    return {
        "empty_dimensions": check_empty_dimensions(fact, dimensions),
        "alias_families": check_alias_families(fact, dimensions),
        "undefined_kpis": undefined,
        "zero_period_rows": check_zero_period(fact),
        "bw_coherence": check_bw_coherence(fact),
        "summary": {
            "dimensions_with_empty_values": len(check_empty_dimensions(fact, dimensions)),
            "alias_family_dimensions": len(check_alias_families(fact, dimensions)),
            "alias_families": sum(e["families"] for e in check_alias_families(fact, dimensions)),
            "undefined_kpi_flags": undefined["total_flags"],
        },
    }
