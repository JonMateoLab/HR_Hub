"""SQLite store of configuration overrides with full history (data/config.sqlite, gitignored).

Append-only: every changed field is one row (version, scope, target, field, before, after, user, at, reason,
kind). A save is one `version` (a batch of rows). The override of a field is its LATEST row, so reverting or
restoring defaults just appends rows; nothing is ever rewritten. On Azure the same schema moves to Postgres.

TRACE: REQ FR-09; ADR-0027 (overrides sobre el YAML versionado, historial completo)
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.paths import DATA_DIR

REASON_MIN = 10
KINDS = ("edit", "revert", "reset", "validate", "invalidate")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS config_change (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    version INTEGER NOT NULL,
    scope TEXT NOT NULL,
    target TEXT NOT NULL,
    field TEXT NOT NULL,
    before TEXT,
    after TEXT,
    user TEXT NOT NULL,
    at TEXT NOT NULL,
    reason TEXT NOT NULL,
    kind TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_config_change_target ON config_change(scope, target, field, id);
CREATE INDEX IF NOT EXISTS ix_config_change_version ON config_change(version);
"""

Key = tuple[str, str, str]  # (scope, target, field)


def default_db_path() -> Path:
    env = os.environ.get("SPP_CONFIG_DB", "").strip()
    return Path(env) if env else DATA_DIR / "config.sqlite"


@dataclass(frozen=True)
class Change:
    scope: str
    target: str
    field: str
    before: Any
    after: Any
    kind: str = "edit"


@dataclass(frozen=True)
class ChangeRow:
    id: int
    version: int
    scope: str
    target: str
    field: str
    before: Any
    after: Any
    user: str
    at: str
    reason: str
    kind: str

    def as_dict(self) -> dict[str, Any]:
        return self.__dict__.copy()


def _dump(v: Any) -> str:
    return json.dumps(v, ensure_ascii=False)


def _load(s: str | None) -> Any:
    return None if s is None else json.loads(s)


class ConfigStore:
    def __init__(self, path: Path | None = None):
        self.path = path or default_db_path()
        self._lock = threading.Lock()
        self._version: int | None = None
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._conn()) as c:
            c.executescript(_SCHEMA)

    def _conn(self) -> sqlite3.Connection:
        c = sqlite3.connect(self.path, timeout=10)
        c.row_factory = sqlite3.Row
        return c

    # ------------------------------------------------------------------ writes
    def append(self, changes: list[Change], *, user: str, reason: str) -> int:
        """Append one version with `changes`; returns its version id. Reason is mandatory (>= 10 chars)."""
        reason = (reason or "").strip()
        if len(reason) < REASON_MIN:
            raise ValueError(f"El motivo debe tener al menos {REASON_MIN} caracteres")
        if not changes:
            raise ValueError("No hay cambios que guardar")
        now = datetime.now(UTC).isoformat(timespec="seconds")
        with self._lock, closing(self._conn()) as c:
            row = c.execute("SELECT COALESCE(MAX(version), 0) FROM config_change").fetchone()
            version = int(row[0]) + 1
            c.executemany(
                "INSERT INTO config_change(version, scope, target, field, before, after, user, at, reason, kind)"
                " VALUES (?,?,?,?,?,?,?,?,?,?)",
                [
                    (
                        version,
                        ch.scope,
                        ch.target,
                        ch.field,
                        _dump(ch.before),
                        _dump(ch.after),
                        user,
                        now,
                        reason,
                        ch.kind,
                    )
                    for ch in changes
                ],
            )
            c.commit()
            self._version = version
        return version

    # ------------------------------------------------------------------ reads
    def version(self) -> int:
        """Current config version (0 = pure YAML defaults). Cheap: cached after the first read / write."""
        if self._version is None:
            with closing(self._conn()) as c:
                self._version = int(
                    c.execute("SELECT COALESCE(MAX(version), 0) FROM config_change").fetchone()[0]
                )
        return self._version

    def state(self, upto_version: int | None = None) -> dict[Key, Any]:
        """Latest `after` per (scope, target, field), optionally as of `upto_version`."""
        sql = "SELECT scope, target, field, after FROM config_change"
        args: tuple = ()
        if upto_version is not None:
            sql += " WHERE version <= ?"
            args = (upto_version,)
        out: dict[Key, Any] = {}
        with closing(self._conn()) as c:
            for r in c.execute(sql + " ORDER BY id", args):
                out[(r["scope"], r["target"], r["field"])] = _load(r["after"])
        return out

    def history(self, scope: str | None = None, target: str | None = None) -> list[ChangeRow]:
        sql, args = "SELECT * FROM config_change", []
        conds = []
        if scope:
            conds.append("scope = ?")
            args.append(scope)
        if target:
            conds.append("target = ?")
            args.append(target)
        if conds:
            sql += " WHERE " + " AND ".join(conds)
        with closing(self._conn()) as c:
            rows = c.execute(sql + " ORDER BY id DESC", args).fetchall()
        return [
            ChangeRow(r["id"], r["version"], r["scope"], r["target"], r["field"], _load(r["before"]),
                      _load(r["after"]), r["user"], r["at"], r["reason"], r["kind"])
            for r in rows
        ]  # fmt: skip


_STORES: dict[Path, ConfigStore] = {}
_STORES_LOCK = threading.Lock()


def get_store() -> ConfigStore:
    """One store per resolved path (tests point SPP_CONFIG_DB at a tmp file)."""
    p = default_db_path()
    with _STORES_LOCK:
        if p not in _STORES:
            _STORES[p] = ConfigStore(p)
        return _STORES[p]
