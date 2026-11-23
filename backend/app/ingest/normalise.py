"""Non-destructive label normalisation (TDS §4).

Dimensions become strings: NaN/'' -> null, integral numbers -> '0' (the PRD shows 0 as a
category). The unmodified label is kept in ``<col>_raw`` whenever normalisation changes any value.

TRACE: REQ FR-02; K-007; TASK T1-ingest
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import pandas as pd
import yaml

from app.paths import CONFIG_DIR

RAW_SUFFIX = "_raw"


def stringify_label(v: Any) -> str | None:
    """Raw label as Excel would display it: blank -> None, 0 -> '0', trailing spaces kept."""
    if v is None or (isinstance(v, float) and pd.isna(v)) or v is pd.NA or v is pd.NaT:
        return None
    if isinstance(v, bool):
        return str(v)
    if isinstance(v, int | float) and float(v) == int(v):
        return str(int(v))
    s = str(v)
    return None if s == "" else s


@lru_cache(maxsize=2)
def load_aliases(path: Path | None = None) -> dict[str, Any]:
    p = path or CONFIG_DIR / "normalisation.yaml"
    d = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    return {"global": d.get("global_aliases") or {}, "by_column": d.get("by_column") or {}}


def normalise_label(value: str | None, column: str, aliases: dict[str, Any]) -> str | None:
    if not isinstance(value, str):
        return None
    v = " ".join(value.split())
    if v == "":
        return None
    v = aliases["by_column"].get(column, {}).get(v, v)
    return aliases["global"].get(v, v)


def normalise_dimensions(df: pd.DataFrame, dimensions: list[str]) -> pd.DataFrame:
    """Returns a copy where each dimension is a normalised string and ``<col>_raw`` exists
    for every dimension whose normalisation changed at least one value."""
    aliases = load_aliases()
    out = df.copy()
    for col in dimensions:
        raw = out[col].map(stringify_label)
        norm = raw.map(lambda v, c=col: normalise_label(v, c, aliases))
        changed = ~((raw == norm) | (raw.isna() & norm.isna()))
        out[col] = norm.astype("str")
        if bool(changed.any()):
            out[col + RAW_SUFFIX] = raw.astype("str")
    return out
