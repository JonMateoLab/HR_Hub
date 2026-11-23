"""Local ParquetRepository: data/loads/<load_id>/{fact.parquet, manifest.json, reports/dq.json}.

TRACE: TDS §1 (state), §4 (salida); TASK T1-repo
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd

from app.paths import LOADS_DIR
from app.repo.frame import aggregate_frame, rows_frame
from app.semantic.request import AggregateRequest, coerce_request

CURRENT_FILE = "CURRENT"


class RepositoryError(LookupError):
    pass


class ParquetRepository:
    def __init__(self, root: Path | None = None):
        self.root = Path(root) if root else LOADS_DIR
        self._frame_cache: tuple[str, pd.DataFrame] | None = None

    # ---- discovery
    def list_loads(self) -> list[str]:
        if not self.root.exists():
            return []
        return sorted(p.name for p in self.root.iterdir() if (p / "fact.parquet").exists())

    def current_load_id(self) -> str | None:
        f = self.root / CURRENT_FILE
        if f.exists():
            return f.read_text(encoding="utf-8").strip() or None
        loads = self.list_loads()
        return loads[-1] if loads else None

    def _dir(self, load_id: str | None) -> Path:
        lid = load_id or self.current_load_id()
        if not lid:
            raise RepositoryError("No load available")
        d = self.root / lid
        if not (d / "fact.parquet").exists():
            raise RepositoryError(f"Unknown load {lid}")
        return d

    # ---- reads
    def get_manifest(self, load_id: str | None = None) -> dict[str, Any]:
        return json.loads((self._dir(load_id) / "manifest.json").read_text(encoding="utf-8"))

    def get_dq(self, load_id: str | None = None) -> dict[str, Any]:
        return json.loads((self._dir(load_id) / "reports" / "dq.json").read_text(encoding="utf-8"))

    def get_fact(self, load_id: str | None = None) -> pd.DataFrame:
        return pd.read_parquet(self._dir(load_id) / "fact.parquet")

    # ---- writes
    def save_load(self, load: Any) -> str:
        d = self.root / load.load_id
        (d / "reports").mkdir(parents=True, exist_ok=True)
        load.fact.to_parquet(d / "fact.parquet", index=False)
        (d / "manifest.json").write_text(
            json.dumps(load.manifest, indent=2, ensure_ascii=False, sort_keys=True), encoding="utf-8"
        )
        (d / "reports" / "dq.json").write_text(
            json.dumps(load.dq, indent=2, ensure_ascii=False, sort_keys=True), encoding="utf-8"
        )
        (self.root / CURRENT_FILE).write_text(load.load_id, encoding="utf-8")
        return load.load_id

    # ---- semantic access (pandas executor: parity reference of the SQL path)
    def _frame(self, load_id: str | None) -> pd.DataFrame:
        lid = load_id or self.current_load_id()
        if self._frame_cache is None or self._frame_cache[0] != lid:
            self._frame_cache = (str(lid), self.get_fact(lid))
        return self._frame_cache[1]

    def aggregate(self, request: AggregateRequest | dict[str, Any]) -> list[dict[str, Any]]:
        req = coerce_request(request)
        return aggregate_frame(self._frame(req.load_id), req)

    def rows(
        self, request: AggregateRequest | dict[str, Any], page: int = 0, page_size: int = 100
    ) -> dict[str, Any]:
        req = coerce_request(request)
        return rows_frame(self._frame(req.load_id), req, page, page_size)

    # ---- per-load free-form metadata (source path, FY): api_meta.json next to the load
    def get_meta(self, load_id: str | None = None) -> dict[str, Any]:
        p = self._dir(load_id) / "api_meta.json"
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}

    def set_meta(self, load_id: str, meta: dict[str, Any]) -> None:
        (self._dir(load_id) / "api_meta.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
        )
