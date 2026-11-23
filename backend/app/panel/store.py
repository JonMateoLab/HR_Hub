"""Per-user Mi panel cards: sibling table `panel_card` in the conversations SQLite (data/consulta.sqlite, override
SPP_CONVERSATIONS_DB, so `make api-test` isolates it too). EVERY method filters by owner: a card of someone else is
indistinguishable from a missing one (CardNotFound -> 404).

A card is a DEFINITION (ADR-0042): {kind, title, created_at, owner, source, definition}. No figure is ever stored.

TRACE: ADR-0042; ADR-0009 (per-user history), ADR-0036 (users)
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import closing
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

MAX_CARDS = 50
MAX_DEFINITION_BYTES = 16 * 1024
TITLE_MAX = 120
LIMIT_REACHED = f"Mi panel admite hasta {MAX_CARDS} tarjetas. Quita alguna para añadir otra."
KINDS = ("consulta", "lens")
WIDTHS = ("full", "half")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS panel_card (
    id TEXT PRIMARY KEY,
    owner TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('consulta','lens')),
    title TEXT NOT NULL,
    position INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    source TEXT NOT NULL,
    definition TEXT NOT NULL,
    dedupe_key TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_panel_owner_pos ON panel_card(owner, position);
"""


class PanelError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


class CardNotFound(LookupError):
    """Missing OR owned by another user (deliberately the same error)."""


@dataclass
class StoredCard:
    id: str
    owner: str
    kind: str
    title: str
    position: int
    created_at: str
    source: dict[str, Any] = field(default_factory=dict)
    definition: dict[str, Any] = field(default_factory=dict)
    width: str = "full"


def clean_title(raw: str) -> str:
    t = " ".join(str(raw or "").split())
    if not t:
        raise PanelError(422, "El título no puede estar vacío.")
    return t if len(t) <= TITLE_MAX else t[: TITLE_MAX - 1].rstrip() + "…"


def _row(r: sqlite3.Row) -> StoredCard:
    return StoredCard(
        id=r["id"], owner=r["owner"], kind=r["kind"], title=r["title"], position=r["position"],
        created_at=r["created_at"], source=json.loads(r["source"]), definition=json.loads(r["definition"]),
        width=r["width"] or "full",
    )  # fmt: skip


class PanelStore:
    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(_SCHEMA)
            if "width" not in {r["name"] for r in db.execute("PRAGMA table_info(panel_card)")}:
                # sibling column, safe for rows written before it existed (they read as full width)
                db.execute("ALTER TABLE panel_card ADD COLUMN width TEXT NOT NULL DEFAULT 'full'")
            db.commit()

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        return db

    def list(self, owner: str) -> list[StoredCard]:
        with closing(self._connect()) as db:
            rows = db.execute(
                "SELECT * FROM panel_card WHERE owner=? ORDER BY position, created_at, id", (owner,)
            ).fetchall()
        return [_row(r) for r in rows]

    def get(self, owner: str, card_id: str) -> StoredCard:
        with closing(self._connect()) as db:
            r = db.execute("SELECT * FROM panel_card WHERE id=? AND owner=?", (card_id, owner)).fetchone()
        if r is None:
            raise CardNotFound(card_id)
        return _row(r)

    def add(
        self, owner: str, kind: str, title: str, source: dict[str, Any], definition: dict[str, Any], *,
        dedupe_key: str,
    ) -> tuple[StoredCard, bool]:  # fmt: skip
        """(card, created). The same definition pinned twice returns the existing card (created=False)."""
        if kind not in KINDS:
            raise PanelError(422, f"Tipo de tarjeta no válido: {kind}")
        title = clean_title(title)
        blob = json.dumps(definition, ensure_ascii=False, sort_keys=True)
        if len(blob.encode("utf-8")) > MAX_DEFINITION_BYTES:
            raise PanelError(413, f"La definición de la tarjeta supera {MAX_DEFINITION_BYTES // 1024} KB.")
        cid = uuid.uuid4().hex
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            dup = db.execute(
                "SELECT * FROM panel_card WHERE owner=? AND dedupe_key=?", (owner, dedupe_key)
            ).fetchone()
            if dup is not None:
                return _row(dup), False
            n = db.execute("SELECT COUNT(*) FROM panel_card WHERE owner=?", (owner,)).fetchone()[0]
            if n >= MAX_CARDS:
                raise PanelError(409, LIMIT_REACHED)
            now = datetime.now(UTC).isoformat(timespec="microseconds")
            db.execute(
                "INSERT INTO panel_card(id,owner,kind,title,position,created_at,source,definition,dedupe_key)"
                " VALUES(?,?,?,?,?,?,?,?,?)",
                (cid, owner, kind, title, n, now, json.dumps(source, ensure_ascii=False), blob, dedupe_key),
            )
            db.commit()
        return self.get(owner, cid), True

    def update(
        self, owner: str, card_id: str, *, title: str | None = None, order: int | None = None,
        width: str | None = None,
    ) -> StoredCard:  # fmt: skip
        if width is not None and width not in WIDTHS:
            raise PanelError(422, f"Ancho no válido: {width}")
        new_title = clean_title(title) if title is not None else None
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            if (
                db.execute("SELECT 1 FROM panel_card WHERE id=? AND owner=?", (card_id, owner)).fetchone()
                is None
            ):
                raise CardNotFound(card_id)
            if new_title is not None:
                db.execute(
                    "UPDATE panel_card SET title=? WHERE id=? AND owner=?", (new_title, card_id, owner)
                )
            if width is not None:
                db.execute("UPDATE panel_card SET width=? WHERE id=? AND owner=?", (width, card_id, owner))
            if order is not None:
                ids = [
                    r[0]
                    for r in db.execute(
                        "SELECT id FROM panel_card WHERE owner=? ORDER BY position, created_at, id", (owner,)
                    )
                ]
                ids.remove(card_id)
                ids.insert(max(0, min(order, len(ids))), card_id)
                for pos, i in enumerate(ids):
                    db.execute("UPDATE panel_card SET position=? WHERE id=?", (pos, i))
            db.commit()
        return self.get(owner, card_id)

    def delete(self, owner: str, card_id: str) -> None:
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            cur = db.execute("DELETE FROM panel_card WHERE id=? AND owner=?", (card_id, owner))
            if cur.rowcount == 0:
                raise CardNotFound(card_id)
            for pos, (i,) in enumerate(
                db.execute(
                    "SELECT id FROM panel_card WHERE owner=? ORDER BY position, created_at, id", (owner,)
                ).fetchall()
            ):
                db.execute("UPDATE panel_card SET position=? WHERE id=?", (pos, i))
            db.commit()
