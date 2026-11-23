"""Book1 -> validated, normalised fact + DQ report + manifest.

CLI: ``uv run python -m app.ingest.pipeline [path-to-Book1.xlsx]``

TRACE: REQ FR-01, FR-02 (TDS §4); TASK T1-ingest; K-001, K-003, K-004
"""

from __future__ import annotations

import hashlib
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from app.ingest.dq import build_dq_report, detect_period
from app.ingest.loader import read_book1, validate_and_coerce
from app.ingest.normalise import normalise_dimensions
from app.ingest.schema import Schema, load_schema
from app.paths import BOOK1_PATH

ENGINE_VERSION = "0.1.0"


@dataclass
class IngestedLoad:
    load_id: str
    fact: pd.DataFrame
    dq: dict[str, Any]
    manifest: dict[str, Any]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def build_load(
    raw: pd.DataFrame, sha256: str, source_name: str, schema: Schema | None = None
) -> IngestedLoad:
    """Pure part of ingestion (no file IO): validate, normalise, DQ, manifest."""
    schema = schema or load_schema()
    coerced = validate_and_coerce(raw, schema)
    fact = normalise_dimensions(coerced, schema.dimensions)
    period = detect_period(fact)
    dq = build_dq_report(fact, schema.dimensions)
    by_source = {str(k): int(v) for k, v in fact.groupby("B", dropna=False).size().items()}
    load_id = sha256[:12]
    manifest = {
        "load_id": load_id,
        "source_file": source_name,
        "sha256": sha256,
        "rows": int(len(fact)),
        "rows_by_source": by_source,
        "columns": int(len(schema.names)),
        "period": period,
        "normalised_dimensions_with_raw": sorted(c[:-4] for c in fact.columns if c.endswith("_raw")),
        "engine_version": ENGINE_VERSION,
    }
    return IngestedLoad(load_id, fact, dq, manifest)


def ingest_book1(path: Path) -> IngestedLoad:
    return build_load(read_book1(path), sha256_file(path), path.name)


def main(argv: list[str] | None = None) -> int:
    from app.repo.factory import default_repository

    argv = sys.argv[1:] if argv is None else argv
    path = Path(argv[0]) if argv else BOOK1_PATH
    load = ingest_book1(path)
    repo = default_repository()  # SPP_REPO=sqlite (default, idempotent by sha256) | parquet
    repo.save_load(load)
    m, s = load.manifest, load.dq["summary"]
    print(f"load {m['load_id']} period={m['period']} rows={m['rows']} by_source={m['rows_by_source']}")
    print(f"DQ: {s}")
    print(f"saved to {getattr(repo, 'root', None) or repo.path} ({m['load_id']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
