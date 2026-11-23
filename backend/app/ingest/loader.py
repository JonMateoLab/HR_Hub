"""Book1 reader + validation against config/columns.yaml.

Only the ingest layer knows Excel (TDS §1 boundaries).

TRACE: REQ FR-01 (TDS §4); K-001
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from app.ingest.schema import Schema, load_schema, normalise_column_name


class IngestError(ValueError):
    """Book1 rejected (maps to HTTP 422 with ``missing`` / ``unexpected`` / ``bad_metrics``)."""

    def __init__(self, message: str, missing=(), unexpected=(), bad_metrics=None):
        super().__init__(message)
        self.missing = list(missing)
        self.unexpected = list(unexpected)
        self.bad_metrics = dict(bad_metrics or {})

    def to_dict(self) -> dict:
        return {
            "error": str(self),
            "missing": self.missing,
            "unexpected": self.unexpected,
            "bad_metrics": self.bad_metrics,
        }


def read_book1(path: Path) -> pd.DataFrame:
    """Header in row 1 (K-001). Column names are whitespace-collapsed."""
    # keep_default_na=False: "N/A" / "NA" / "None" are real labels in Book1 (Country/ Location = "N/A"),
    # only genuinely empty cells are missing.
    df = pd.read_excel(path, engine="openpyxl", header=0, keep_default_na=False, na_values=[""])
    df.columns = [normalise_column_name(c) for c in df.columns]
    return df


def validate_and_coerce(df: pd.DataFrame, schema: Schema | None = None) -> pd.DataFrame:
    """Checks the column set (95) and that metrics are numeric or empty.
    Returns the frame in schema column order with metrics as float64."""
    schema = schema or load_schema()
    cols = list(df.columns)
    missing = [c for c in schema.names if c not in cols]
    unexpected = [c for c in cols if c not in schema.names]
    dup = sorted({c for c in cols if cols.count(c) > 1})
    if missing or unexpected or dup:
        raise IngestError(
            f"Column mismatch: {len(missing)} missing, {len(unexpected)} unexpected, {len(dup)} duplicated",
            missing,
            unexpected,
        )
    out = df[schema.names].copy()
    bad: dict[str, int] = {}
    for m in schema.metrics:
        num = pd.to_numeric(out[m], errors="coerce")
        n_bad = int((num.isna() & out[m].notna()).sum())
        if n_bad:
            bad[m] = n_bad
        out[m] = num.astype("float64")
    if bad:
        raise IngestError("Non-numeric values in metric columns", bad_metrics=bad)
    return out
