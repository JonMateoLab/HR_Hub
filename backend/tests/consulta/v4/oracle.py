"""Independent oracle for the `-m data` tests: sums computed with pandas on the fact frame of the load, row by row,
with NO use of the semantic compiler, the request contract or the signed normal form. If the compiler's
inclusion-exclusion were wrong, these would disagree."""

from __future__ import annotations

import pandas as pd

BLOCKS = {
    "NS": ["LS", "Grifols"],
    "JMP": ["CGS", "Puig", "Corte Ingles"],
    "AM": ["Inditex", "RTL", "Mercadona"],
    "AG": ["AUTO SUPP", "A&D"],
    "BP": ["IE", "Gestamp Gonvarri"],
    "JC": ["I&S", "Acciona", "FCC", "ACS"],
    "MO": ["Ferrovial", "MOBILITY"],
}  # mirrors config/views/responsable-*.yaml (D6); the catalog test asserts they agree


def lab(df: pd.DataFrame, dim: str) -> pd.Series:
    col = dim + "_raw" if dim + "_raw" in df.columns else dim
    return df[col].astype("object").map(lambda v: None if pd.isna(v) else str(v).casefold())


def isin(df: pd.DataFrame, dim: str, values) -> pd.Series:
    want = {v.casefold() for v in values if v is not None}
    s = lab(df, dim)
    m = s.isin(want)
    return m | s.isna() if None in values else m


def pnl(df: pd.DataFrame) -> pd.DataFrame:
    """P&L rows (row type MMB): where Revenue, Sales, CCI, plan and backlog live (K-060)."""
    return df[df["B"] == "MMB"]


def total(df: pd.DataFrame, mask: pd.Series, col: str) -> float:
    return float(df.loc[mask, col].fillna(0.0).sum())


def by_group(df: pd.DataFrame, dim: str, cols: list[str], mask: pd.Series | None = None) -> dict:
    """{folded label: {col: sum}} over the rows of `mask`."""
    d = df if mask is None else df[mask]
    keys = lab(d, dim)
    out: dict = {}
    for k, g in d.groupby(keys, dropna=False, sort=False):
        out[None if pd.isna(k) else k] = {c: float(g[c].fillna(0.0).sum()) for c in cols}
    return out
