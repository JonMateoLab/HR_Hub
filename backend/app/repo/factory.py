"""Default repository selection: env ``SPP_REPO=sqlite|parquet`` (default sqlite, ADR-0024).

TRACE: ADR-0024
"""

from __future__ import annotations

import os

from app.repo.base import FinancialsRepository


def default_repository() -> FinancialsRepository:
    kind = os.environ.get("SPP_REPO", "sqlite").strip().lower()
    if kind == "parquet":
        from app.repo.parquet import ParquetRepository

        return ParquetRepository()
    if kind == "sqlite":
        from app.repo.sqlite import SqliteRepository

        return SqliteRepository()
    raise ValueError(f"SPP_REPO must be 'sqlite' or 'parquet', got {kind!r}")
