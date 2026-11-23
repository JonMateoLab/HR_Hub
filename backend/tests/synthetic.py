"""SYNTHETIC fixtures: tiny Book1-shaped frames. No real data, invented labels and numbers.

TRACE: TDS §9 (unit lane uses small synthetic fixtures labelled as such)
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from app.ingest.schema import load_schema

SYNTHETIC = "SYNTHETIC"


def make_raw_book1(rows: list[dict]) -> pd.DataFrame:
    """Rows -> frame with all 95 schema columns (dims default None, metrics default 0.0)."""
    schema = load_schema()
    data = {}
    for c in schema.columns:
        default = 0.0 if c.role == "metric" else None
        data[c.name] = [r.get(c.name, default) for r in rows]
    df = pd.DataFrame(data)
    for c in schema.columns:
        if c.role == "dimension":
            df[c.name] = df[c.name].astype(object)
    return df


def base_row(**kw) -> dict:
    r = {
        "B": "MMB",
        "Quarter": "Q1",
        "Month": "Sep",
        "G Bucket": "G1",
        "Sub-CG": "AAA",
        "Sub-Ind": "ind1",
        "Master Client Level 1 Name": "CLIENT-A",
        "Service Dimension": "OPERATIONS",
        "Service Group": "BPMS",
        "Country/ Location": "Spain",
    }
    r.update(kw)
    return r


def synthetic_rows(seed: int = 7, n: int = 60) -> list[dict]:
    """Deterministic random MMB rows (plus a few edge-case rows: label variants, 0, blank)."""
    rng = np.random.default_rng(seed)
    subcgs = ["AAA", "BBB", "CCC", 0]
    inds = ["ind1", "ind2", "ind3"]
    clients = ["CLIENT-A", "CLIENT-B", "Consumer ", "CLIENT-C"]
    sds = ["OPERATIONS", "Operations", "TECHNOLOGY SERVICES", "Technology Services"]
    rows = []
    for i in range(n):
        rev = round(float(rng.uniform(0, 1000)), 3)
        py = round(float(rng.uniform(0, 900)), 3) if i % 7 else 0.0
        rows.append(
            base_row(
                **{
                    "Sub-CG": subcgs[i % 4],
                    "Sub-Ind": inds[i % 3],
                    "Master Client Level 1 Name": clients[(i // 2) % 4],
                    "Service Dimension": sds[i % 4],
                    "Country/ Location": ["Spain", "Portugal"][i % 2],
                    "G Bucket": None if i % 11 == 0 else "G1",
                    "Sales": round(float(rng.uniform(0, 500)), 3),
                    "Sales Restated": round(float(rng.uniform(0, 500)), 3),
                    "Sales Prior Year": py,
                    "Sales Plan": round(float(rng.uniform(0, 500)), 3),
                    "Sales B/(W) Plan": round(float(rng.uniform(-50, 50)), 3),
                    "Revenue": rev,
                    "Revenue Restated": round(rev * 1.1, 3),
                    "Revenue Prior Year": py,
                    "Revenue Plan": round(float(rng.uniform(0, 1000)), 3),
                    "Revenue B/(W) Plan": round(float(rng.uniform(-80, 80)), 3),
                    "Contract CI": round(rev * 0.3, 3),
                    "Contract CI Plan": round(float(rng.uniform(0, 300)), 3),
                    "Contract CI Prior Year": round(py * 0.25, 3),
                    "Missing Revenues": 5.0 if i % 9 == 0 else 0.0,
                    "Missing CCI": 1.5 if i % 9 == 0 else 0.0,
                    "Business Development": round(float(rng.uniform(0, 20)), 3),
                    "Total Backlog": round(float(rng.uniform(0, 5000)), 3),
                }
            )
        )
    # non-MMB rows must never leak into P&L sums
    rows.append(base_row(B="EAC", **{"CTD Rev": 10.0, "EAC Rev": 20.0}))
    return rows
