"""Loads every data/loads/<id>/fact.parquet into data/spp.sqlite (idempotent by sha256).

Usage: python scripts/migrate_parquet_to_sqlite.py [--loads DIR] [--db PATH] [--verify]
``--verify`` checks per load that SqliteRepository.get_fact() equals the parquet frame.
The parquet files are never modified or deleted.

TRACE: ADR-0024
"""

from __future__ import annotations

import argparse
import sys
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.paths import LOADS_DIR  # noqa: E402
from app.repo.parquet import ParquetRepository  # noqa: E402
from app.repo.sqlite import SqliteRepository, default_db_path  # noqa: E402


def migrate(loads_dir: Path, db: Path, verify: bool = False) -> list[str]:
    src, dst = ParquetRepository(loads_dir), SqliteRepository(db)
    done: list[str] = []
    for lid in src.list_loads():
        fact = src.get_fact(lid)
        manifest, dq, meta = src.get_manifest(lid), src.get_dq(lid), src.get_meta(lid)
        mtime = (loads_dir / lid / "fact.parquet").stat().st_mtime
        stamp = datetime.fromtimestamp(mtime, UTC).isoformat(timespec="seconds")
        new = dst.find_by_sha256(manifest["sha256"]) is None
        dst.save_load(SimpleNamespace(load_id=lid, fact=fact, manifest=manifest, dq=dq), ingested_at=stamp)
        if meta:
            dst.set_meta(lid, meta)
        if verify:
            back = dst.get_fact(lid)
            assert list(back.columns) == list(fact.columns), f"{lid}: column order differs"
            for c in fact.columns:
                a, b = fact[c], back[c]
                same = (a.isna() == b.isna()).all() and (
                    a.dropna().reset_index(drop=True) == b.dropna().reset_index(drop=True)
                ).all()
                assert same, f"{lid}: column {c!r} differs after round trip"
        print(f"{'migrated' if new else 'already present'}: {lid} rows={len(fact)}")
        done.append(lid)
    cur = src.current_load_id()
    if cur:
        dst.save_load(
            SimpleNamespace(load_id=cur, fact=None, manifest=src.get_manifest(cur), dq={})
        )  # re-points current
    return done


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--loads", type=Path, default=LOADS_DIR)
    ap.add_argument("--db", type=Path, default=default_db_path())
    ap.add_argument("--verify", action="store_true")
    a = ap.parse_args()
    done = migrate(a.loads, a.db, a.verify)
    print(f"{len(done)} load(s) -> {a.db}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
