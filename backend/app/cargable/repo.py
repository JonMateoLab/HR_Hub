"""Parquet repository of chargeability loads: ``<root>/<load_id>/{fact.parquet, goals.parquet, manifest.json, dq.json}``.

The engine and the API only ever get data through this class (spec §3); neither knows about Excel.
Loads are idempotent: the id is the first 12 hex chars of the source file's sha256.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from app.cargable.ingest import CargableLoad
from app.cargable.paths import LOADS_DIR

CURRENT_FILE = "CURRENT"


class RepositoryError(LookupError):
    pass


@dataclass
class StoredLoad:
    load_id: str
    fact: pd.DataFrame
    goals: pd.DataFrame
    manifest: dict[str, Any]
    dq: dict[str, Any]


class CargableRepository:
    def __init__(self, root: Path | None = None):
        self.root = Path(root) if root else LOADS_DIR

    def list_loads(self) -> list[str]:
        if not self.root.exists():
            return []
        return sorted(p.name for p in self.root.iterdir() if (p / "fact.parquet").exists())

    def current_load_id(self) -> str | None:
        f = self.root / CURRENT_FILE
        if f.exists():
            lid = f.read_text(encoding="utf-8").strip()
            if lid:
                return lid
        loads = self.list_loads()
        return loads[-1] if loads else None

    def _dir(self, load_id: str | None) -> Path:
        lid = load_id or self.current_load_id()
        if not lid:
            raise RepositoryError("No load available: run `python -m app.cargable.ingest --save`")
        d = self.root / lid
        if not (d / "fact.parquet").exists():
            raise RepositoryError(f"Unknown load {lid}")
        return d

    def save_load(self, load: CargableLoad) -> str:
        d = self.root / load.load_id
        d.mkdir(parents=True, exist_ok=True)
        load.fact.to_parquet(d / "fact.parquet", index=False)
        load.goals.to_parquet(d / "goals.parquet", index=False)
        (d / "manifest.json").write_text(
            json.dumps(load.manifest, indent=2, ensure_ascii=False, sort_keys=True), encoding="utf-8"
        )
        (d / "dq.json").write_text(json.dumps(load.dq, indent=2, ensure_ascii=False, sort_keys=True), encoding="utf-8")
        # CURRENT is always the most recent CUT (by as_of), whatever the order the cuts were saved in
        latest = self.cuts()[-1]["load_id"]
        (self.root / CURRENT_FILE).write_text(latest, encoding="utf-8")
        return load.load_id

    def cuts(self) -> list[dict[str, Any]]:
        """Every saved cut, oldest first: ``[{load_id, as_of, source_file}]`` (manifests only, cheap)."""
        out = []
        for lid in self.list_loads():
            m = json.loads((self.root / lid / "manifest.json").read_text(encoding="utf-8"))
            out.append({"load_id": lid, "as_of": (m.get("as_of") or [""])[0], "source_file": m.get("source_file")})
        return sorted(out, key=lambda c: (c["as_of"], c["load_id"]))

    def previous_load_id(self, load_id: str | None = None) -> str | None:
        """Id of the cut right before ``load_id`` (default: the current one) by date, or None on the first cut. Manifests only."""
        ids = [c["load_id"] for c in self.cuts()]
        lid = load_id or self.current_load_id()
        if lid not in ids or ids.index(lid) == 0:
            return None
        return ids[ids.index(lid) - 1]

    def get_previous(self, load_id: str | None = None) -> StoredLoad | None:
        """The cut right before ``load_id`` (default: the current one) by date, or None on the first cut."""
        pid = self.previous_load_id(load_id)
        return self.get(pid) if pid else None

    def get_all(self) -> list[StoredLoad]:
        """Every cut, oldest first (for the historical views)."""
        return [self.get(c["load_id"]) for c in self.cuts()]

    def get(self, load_id: str | None = None, as_of: str | None = None) -> StoredLoad:
        """A cut by id, or by its date (``as_of`` like ``2026-10-31``); the most recent one by default."""
        if as_of and not load_id:
            match = [c for c in self.cuts() if c["as_of"] == as_of]
            if not match:
                raise RepositoryError(f"No cut with as_of={as_of}")
            load_id = match[-1]["load_id"]
        d = self._dir(load_id)
        return StoredLoad(
            load_id=d.name,
            fact=pd.read_parquet(d / "fact.parquet"),
            goals=pd.read_parquet(d / "goals.parquet"),
            manifest=json.loads((d / "manifest.json").read_text(encoding="utf-8")),
            dq=json.loads((d / "dq.json").read_text(encoding="utf-8")),
        )
