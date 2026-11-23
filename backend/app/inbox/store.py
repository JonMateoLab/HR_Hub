"""data/inbox.sqlite: per-user inbox items (read / unread / dismissed) and preferences. Local state, gitignored (data/).

PK (user, item_id) with item_id = hash(load_id, alert_id): one item per alert per load, ever (INSERT OR IGNORE).

TRACE: REQ FR-15; ADR-0033
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Status = Literal["unread", "read", "dismissed"]


class StoredItem(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    user: str
    load_id: str
    period_label: str
    alert_id: str
    rule_id: str
    status: Status
    created_at: str
    read_at: str | None = None
    payload: dict
    scope: dict


class Prefs(BaseModel):
    model_config = ConfigDict(frozen=True)

    perimeter: list[str] | None = None  # None = the whole grant of users.yaml
    muted_rules: list[str] = Field(default_factory=list)
    email_digest: bool = False  # ADR-0033: email is opt-in, off by default (design only until Azure)


_SCHEMA = """
CREATE TABLE IF NOT EXISTS items (
  user TEXT NOT NULL, item_id TEXT NOT NULL, load_id TEXT NOT NULL, period_label TEXT NOT NULL,
  alert_id TEXT NOT NULL, rule_id TEXT NOT NULL, payload TEXT NOT NULL, scope TEXT NOT NULL,
  rank INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'unread',
  created_at TEXT NOT NULL, read_at TEXT, dismissed_at TEXT,
  PRIMARY KEY (user, item_id)
);
CREATE INDEX IF NOT EXISTS items_user_status ON items (user, status);
CREATE TABLE IF NOT EXISTS prefs (
  user TEXT PRIMARY KEY, perimeter TEXT, muted_rules TEXT NOT NULL DEFAULT '[]',
  email_digest INTEGER NOT NULL DEFAULT 0, updated_at TEXT NOT NULL
);
"""


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="microseconds")


class InboxStore:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._conn() as c:
            c.executescript(_SCHEMA)

    @contextmanager
    def _conn(self):
        with closing(sqlite3.connect(self.path, timeout=10)) as c:
            c.row_factory = sqlite3.Row
            with c:
                yield c

    # ------------------------------------------------------------------ items
    def insert_items(self, user: str, rows: list[dict]) -> int:
        """Rows: item_id, load_id, period_label, alert_id, rule_id, payload, scope, rank. Returns how many were NEW."""
        now = _now()
        n = 0
        with self._conn() as c:
            for r in rows:
                cur = c.execute(
                    "INSERT OR IGNORE INTO items (user,item_id,load_id,period_label,alert_id,rule_id,payload,scope,rank,created_at)"
                    " VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (user, r["item_id"], r["load_id"], r["period_label"], r["alert_id"], r["rule_id"],
                     json.dumps(r["payload"], ensure_ascii=False), json.dumps(r["scope"]), r["rank"], now),
                )  # fmt: skip
                n += cur.rowcount
        return n

    def list_items(self, user: str) -> list[StoredItem]:
        """Every item of `user`, newest load first, engine rank within a load."""
        with self._conn() as c:
            rows = c.execute(
                "SELECT * FROM items WHERE user=? ORDER BY created_at DESC, rank ASC, item_id ASC", (user,)
            ).fetchall()
        return [
            StoredItem(
                id=r["item_id"], user=r["user"], load_id=r["load_id"], period_label=r["period_label"],
                alert_id=r["alert_id"], rule_id=r["rule_id"], status=r["status"], created_at=r["created_at"],
                read_at=r["read_at"], payload=json.loads(r["payload"]), scope=json.loads(r["scope"]),
            )
            for r in rows
        ]  # fmt: skip

    def set_status(self, user: str, item_ids: list[str], status: Status) -> int:
        """Moves items of `user` to `status`. Returns how many rows exist for those ids (0 = unknown / not yours)."""
        if not item_ids:
            return 0
        now = _now()
        col = {"read": "read_at", "dismissed": "dismissed_at"}.get(status)
        marks = ",".join("?" * len(item_ids))
        with self._conn() as c:
            reset = ", read_at=NULL" if status == "unread" else ""  # back to unread: the item was never read
            sql = f"UPDATE items SET status=?{f', {col}=?' if col else ''}{reset} WHERE user=? AND item_id IN ({marks})"
            args = [status, *([now] if col else []), user, *item_ids]
            return c.execute(sql, args).rowcount

    # ------------------------------------------------------------------ preferences
    def get_prefs(self, user: str) -> Prefs:
        with self._conn() as c:
            r = c.execute("SELECT * FROM prefs WHERE user=?", (user,)).fetchone()
        if r is None:
            return Prefs()
        return Prefs(
            perimeter=None if r["perimeter"] is None else json.loads(r["perimeter"]),
            muted_rules=json.loads(r["muted_rules"]),
            email_digest=bool(r["email_digest"]),
        )

    def set_prefs(self, user: str, **changes) -> Prefs:
        """Merges `perimeter` / `muted_rules` / `email_digest` (pass perimeter=None to go back to the whole grant)."""
        cur = self.get_prefs(user).model_dump()
        cur.update(changes)
        p = Prefs(**cur)
        with self._conn() as c:
            c.execute(
                "INSERT INTO prefs (user,perimeter,muted_rules,email_digest,updated_at) VALUES (?,?,?,?,?)"
                " ON CONFLICT(user) DO UPDATE SET perimeter=excluded.perimeter, muted_rules=excluded.muted_rules,"
                " email_digest=excluded.email_digest, updated_at=excluded.updated_at",
                (user, None if p.perimeter is None else json.dumps(p.perimeter), json.dumps(p.muted_rules),
                 int(p.email_digest), _now()),
            )  # fmt: skip
        return p
