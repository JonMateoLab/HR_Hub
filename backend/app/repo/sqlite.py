"""SqliteRepository: data/spp.sqlite (WAL, foreign keys) behind FinancialsRepository.

Tables: ``loads`` (one row per ingested Book1), ``fact`` (one row per Book1 row; 95 Book1 columns as
snake_case slugs, REAL for measures / TEXT for dimensions, plus ``<dim>_raw`` = the raw Book1 label
(NULL when normalisation did not change the column in that load) and ``<dim>_ck`` = the case-folded
effective raw label, the Excel-pivot matching key), ``meta`` (current load pointer).
Ingest is idempotent by sha256. Aggregation goes through app.semantic.compiler (parameterised SQL).

TRACE: ADR-0024; TDS §3-5; K-007, K-013; docs/design/09-AZURE-ARCHITECTURE.md (Postgres DDL)
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from app.ingest.normalise import RAW_SUFFIX as FRAME_RAW_SUFFIX
from app.ingest.schema import load_schema
from app.paths import DATA_DIR
from app.repo.parquet import RepositoryError
from app.semantic.compiler import compile_aggregate, compile_labels, compile_rows, resolve
from app.semantic.layer import CK_SUFFIX, RAW_SUFFIX, SemanticLayer, load_layer
from app.semantic.request import AggregateRequest, coerce_request

SCHEMA_VERSION = 1
FACT_INDEXED_DIMS = (
    "Sub-CG",
    "Sub-Ind",
    "Cluster",
    "Segment",
    "MM-Cluster",
    "Master Client Level 1 Name",
    "Country/ Location",
)
INSERT_CHUNK = 2000


def default_db_path() -> Path:
    return Path(os.environ.get("SPP_DB_PATH") or DATA_DIR / "spp.sqlite")


def ddl(layer: SemanticLayer | None = None) -> list[str]:
    """CREATE statements (dialect-neutral apart from SQLite type names REAL/TEXT/INTEGER)."""
    layer = layer or load_layer()
    schema = load_schema()
    cols = ['"load_id" TEXT NOT NULL REFERENCES loads(load_id)', '"row_id" INTEGER NOT NULL']
    for c in schema.columns:
        cols.append(f'"{layer.slugs[c.name]}" {"REAL" if c.role == "metric" else "TEXT"}')
    for d in schema.dimensions:
        cols.append(f'"{layer.slugs[d]}{RAW_SUFFIX}" TEXT')
        cols.append(f'"{layer.slugs[d]}{CK_SUFFIX}" TEXT')
    cols.append('PRIMARY KEY ("load_id", "row_id")')
    out = [
        "CREATE TABLE IF NOT EXISTS loads (load_id TEXT PRIMARY KEY, sha256 TEXT NOT NULL UNIQUE, "
        "period_fy TEXT, period_month TEXT, period_quarter TEXT, ingested_at TEXT NOT NULL, "
        "source_file TEXT, rows INTEGER NOT NULL, manifest_json TEXT NOT NULL, dq_json TEXT, meta_json TEXT)",
        "CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT)",
        f"CREATE TABLE IF NOT EXISTS fact ({', '.join(cols)})",
        'CREATE INDEX IF NOT EXISTS ix_fact_b ON fact ("load_id", "b")',
    ]
    for d in FACT_INDEXED_DIMS:
        s = layer.slugs[d]
        out.append(f'CREATE INDEX IF NOT EXISTS ix_fact_{s} ON fact ("load_id", "{s}")')
        out.append(f'CREATE INDEX IF NOT EXISTS ix_fact_{s}_ck ON fact ("load_id", "{s}{CK_SUFFIX}")')
    return out


def _clean(series: pd.Series) -> list[Any]:
    return series.astype("object").where(series.notna(), None).tolist()


class SqliteRepository:
    def __init__(self, path: Path | str | None = None):
        self.path = Path(path) if path else default_db_path()
        self.layer = load_layer()
        self._local = threading.local()
        self._write_lock = threading.Lock()
        self._label_cache: dict[Any, dict[str, str | None]] = {}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._write_lock:
            con = self._con()
            for stmt in ddl(self.layer):
                con.execute(stmt)
            con.commit()

    # ---- connection (one per thread; WAL = concurrent readers)
    def _con(self) -> sqlite3.Connection:
        con = getattr(self._local, "con", None)
        if con is None:
            con = sqlite3.connect(self.path, timeout=30)
            con.execute("PRAGMA journal_mode=WAL")
            con.execute("PRAGMA foreign_keys=ON")
            con.execute("PRAGMA synchronous=NORMAL")
            con.execute("PRAGMA cache_size=-65536")  # 64 MB page cache: the whole fact table stays hot
            self._local.con = con
        return con

    # ---- discovery
    def list_loads(self) -> list[str]:
        return [r[0] for r in self._con().execute("SELECT load_id FROM loads ORDER BY ingested_at, load_id")]

    def current_load_id(self) -> str | None:
        con = self._con()
        row = con.execute("SELECT value FROM meta WHERE key = 'current_load_id'").fetchone()
        if row and row[0]:
            return row[0]
        loads = self.list_loads()
        return loads[-1] if loads else None

    def _lid(self, load_id: str | None) -> str:
        lid = load_id or self.current_load_id()
        if not lid:
            raise RepositoryError("No load available")
        if not self._con().execute("SELECT 1 FROM loads WHERE load_id = ?", (lid,)).fetchone():
            raise RepositoryError(f"Unknown load {lid}")
        return lid

    def find_by_sha256(self, sha256: str) -> str | None:
        row = self._con().execute("SELECT load_id FROM loads WHERE sha256 = ?", (sha256,)).fetchone()
        return row[0] if row else None

    # ---- reads
    def _json(self, column: str, load_id: str | None) -> dict[str, Any]:
        lid = self._lid(load_id)
        row = self._con().execute(f"SELECT {column} FROM loads WHERE load_id = ?", (lid,)).fetchone()
        return json.loads(row[0]) if row and row[0] else {}

    def get_manifest(self, load_id: str | None = None) -> dict[str, Any]:
        return self._json("manifest_json", load_id)

    def get_dq(self, load_id: str | None = None) -> dict[str, Any]:
        return self._json("dq_json", load_id)

    def get_meta(self, load_id: str | None = None) -> dict[str, Any]:
        return self._json("meta_json", load_id)

    def set_meta(self, load_id: str, meta: dict[str, Any]) -> None:
        lid = self._lid(load_id)
        with self._write_lock:
            con = self._con()
            con.execute(
                "UPDATE loads SET meta_json = ?, period_fy = ? WHERE load_id = ?",
                (json.dumps(meta, ensure_ascii=False, sort_keys=True), meta.get("fy"), lid),
            )
            con.commit()

    def get_fact(self, load_id: str | None = None) -> pd.DataFrame:
        """The load as the DataFrame ingest produced (same columns, order and dtypes). Used by legacy
        callers (drill, export, reconcile); the view engine goes through ``aggregate`` instead."""
        lid = self._lid(load_id)
        manifest = self.get_manifest(lid)
        schema, layer = load_schema(), self.layer
        with_raw = set(manifest.get("normalised_dimensions_with_raw") or [])
        names = list(schema.names)
        names += [d + FRAME_RAW_SUFFIX for d in schema.dimensions if d in with_raw]
        sql_cols = []
        for n in names:
            if n.endswith(FRAME_RAW_SUFFIX) and n not in schema.names:
                sql_cols.append(f'"{layer.slugs[n[: -len(FRAME_RAW_SUFFIX)]]}{RAW_SUFFIX}"')
            else:
                sql_cols.append(f'"{layer.slugs[n]}"')
        cur = self._con().execute(
            f'SELECT {", ".join(sql_cols)} FROM fact WHERE "load_id" = ? ORDER BY "row_id"', (lid,)
        )
        data = cur.fetchall()
        metrics = set(schema.metrics)
        out: dict[str, pd.Series] = {}
        for i, n in enumerate(names):
            col = [r[i] for r in data]
            out[n] = pd.Series(col, dtype="float64") if n in metrics else pd.Series(col, dtype="str")
        return pd.DataFrame(out)

    # ---- writes
    def save_load(self, load: Any, *, ingested_at: str | None = None) -> str:
        """Idempotent by sha256: re-ingesting the same Book1 only re-points ``current``."""
        sha = load.manifest["sha256"]
        existing = self.find_by_sha256(sha)
        if existing:
            self._set_current(existing)
            return existing
        if self._con().execute("SELECT 1 FROM loads WHERE load_id = ?", (load.load_id,)).fetchone():
            raise RepositoryError(f"load_id {load.load_id} already exists with a different sha256")
        layer, schema = self.layer, load_schema()
        fact: pd.DataFrame = load.fact
        names = list(schema.names)
        cols = ["load_id", "row_id"] + [layer.slugs[n] for n in names]
        cols += [f"{layer.slugs[d]}{RAW_SUFFIX}" for d in schema.dimensions]
        cols += [f"{layer.slugs[d]}{CK_SUFFIX}" for d in schema.dimensions]
        n = len(fact)
        values: list[list[Any]] = [[load.load_id] * n, list(range(n))]
        values += [_clean(fact[c]) for c in names]
        raw_cols: list[list[Any]] = []
        for d in schema.dimensions:
            raw_cols.append(
                _clean(fact[d + FRAME_RAW_SUFFIX]) if d + FRAME_RAW_SUFFIX in fact.columns else [None] * n
            )
        values += raw_cols
        for d, raw in zip(schema.dimensions, raw_cols, strict=True):
            eff = [r if r is not None else v for r, v in zip(raw, _clean(fact[d]), strict=True)]
            values.append([None if v is None else v.casefold() for v in eff])
        period = load.manifest.get("period") or {}
        stamp = ingested_at or datetime.now(UTC).isoformat(timespec="seconds")
        placeholders = ", ".join("?" for _ in cols)
        insert = (
            f"INSERT INTO fact ({', '.join(chr(34) + c + chr(34) for c in cols)}) VALUES ({placeholders})"
        )
        with self._write_lock:
            con = self._con()
            try:
                con.execute("BEGIN")
                con.execute(
                    "INSERT INTO loads (load_id, sha256, period_fy, period_month, period_quarter, ingested_at, "
                    "source_file, rows, manifest_json, dq_json) VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (
                        load.load_id,
                        sha,
                        None,
                        period.get("month"),
                        period.get("quarter"),
                        stamp,
                        load.manifest.get("source_file"),
                        n,
                        json.dumps(load.manifest, ensure_ascii=False, sort_keys=True),
                        json.dumps(load.dq, ensure_ascii=False, sort_keys=True),
                    ),
                )
                rows = list(zip(*values, strict=True))
                for i in range(0, n, INSERT_CHUNK):
                    con.executemany(insert, rows[i : i + INSERT_CHUNK])
                con.execute(
                    "INSERT INTO meta (key, value) VALUES ('current_load_id', ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (load.load_id,),
                )
                con.commit()
            except Exception:
                con.rollback()
                raise
        return load.load_id

    def _set_current(self, load_id: str) -> None:
        with self._write_lock:
            con = self._con()
            con.execute(
                "INSERT INTO meta (key, value) VALUES ('current_load_id', ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (load_id,),
            )
            con.commit()

    # ---- semantic access
    def aggregate(self, request: AggregateRequest | dict[str, Any]) -> list[dict[str, Any]]:
        req = coerce_request(request)
        lid = self._lid(req.load_id)
        r = resolve(req, self.layer)
        con = self._con()
        main = compile_aggregate(r, lid, layer=self.layer)
        recs = con.execute(main.sql, main.params).fetchall()
        labels: list[dict[str, Any]] = []
        if r.match == "raw":
            for d in r.group:
                lq = compile_labels(r, lid, d.name, layer=self.layer)
                labels.append(self._labels(lid, r, d.name, lq))
        ng, units = len(r.group), r.units
        out: list[dict[str, Any]] = []
        for rec in recs:
            row: dict[str, Any] = {}
            for i, d in enumerate(r.group):
                key = rec[i]
                row[d.name] = key if r.match == "norm" or key is None else labels[i].get(key, key)
            for j, om in enumerate(r.measures):
                row[om.alias] = float(rec[ng + j])
            row["_units"] = units
            row["_n_rows"] = int(rec[ng + len(r.measures)])
            row["_first_row"] = None if rec[-1] is None else int(rec[-1])
            out.append(row)
        return out

    def _labels(self, lid: str, r: Any, dim: str, lq: Any) -> dict[str, str | None]:
        """key -> display label (raw label of the key's first row); cached per (load, filters, dim)."""
        sig = (lid, r.row_types, tuple((f.dim.name, f.include, f.exclude) for f in r.filters), dim)
        hit = self._label_cache.get(sig)
        if hit is None:
            best: dict[str, tuple[int, str | None]] = {}
            for k, lab, first in self._con().execute(lq.sql, lq.params):
                if k not in best or first < best[k][0]:
                    best[k] = (first, lab)
            hit = {k: v[1] for k, v in best.items()}
            if len(self._label_cache) >= 512:
                self._label_cache.pop(next(iter(self._label_cache)))
            self._label_cache[sig] = hit
        return hit

    def rows(
        self, request: AggregateRequest | dict[str, Any], page: int = 0, page_size: int = 100
    ) -> dict[str, Any]:
        req = coerce_request(request)
        lid = self._lid(req.load_id)
        r = resolve(req, self.layer, allow_no_measures=True)
        pq, cq, cols = compile_rows(r, lid, page, page_size, layer=self.layer)
        con = self._con()
        data = con.execute(pq.sql, pq.params).fetchall()
        total = con.execute(cq.sql, cq.params).fetchone()[0]
        size = pq.params[-2]
        pg = pq.params[-1] // size
        return {
            "rows": [dict(zip(cols, rec, strict=True)) for rec in data],
            "total": int(total),
            "page": pg,
            "page_size": size,
            "capped": total > (pg + 1) * size,
        }

    def close(self) -> None:
        con = getattr(self._local, "con", None)
        if con is not None:
            con.close()
            self._local.con = None
