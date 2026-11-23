"""Mi panel: tarjetas guardadas del portal de cargabilidad.

Adapta el patrón de ``app/panel/store.py`` (el asset de SPP) y conserva sus dos garantías buenas:

* **TODA** consulta filtra por dueño: la tarjeta de otro es indistinguible de una que no existe;
* una tarjeta es una **DEFINICIÓN, nunca una cifra** (ADR-0042). Las cifras se recalculan al pintarla.

Lo que cambia respecto al original, y es lo que aporta aquí:

* los tipos son los de este portal, ``focus`` (un perímetro de Foco) y ``consulta`` (una pregunta con su ámbito);
* cada tarjeta guarda **cómo quiere mirar el tiempo** (``cut_mode``):
    - ``pinned``: siempre el corte sobre el que se guardó. Es el resultado de esa quincena, congelado.
    - ``latest``: se recalcula sobre el corte más reciente. Es una pregunta viva.
  Sin esa distinción, una tarjeta guardada el 15/11 y mirada en diciembre engaña: no se sabe si enseña lo de entonces o
  lo de ahora. Esta es la razón de ser del módulo, no un detalle.

Base de datos propia (``<CARGABLE_DATA_DIR>/panel.sqlite``): no se mezcla con la del asset original.

NOTA sobre el dueño: hoy es un espacio de nombres, **no un permiso**. Ver ``panel.owner_of``.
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

from app.cargable.paths import DATA_DIR

MAX_CARDS = 50
MAX_DEFINITION_BYTES = 16 * 1024
TITLE_MAX = 120
LIMIT_REACHED = f"Mi panel admite hasta {MAX_CARDS} tarjetas. Quita alguna para añadir otra."
KINDS = ("focus", "consulta")
CUT_MODES = ("pinned", "latest")

PANEL_DB = DATA_DIR / "panel.sqlite"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS cargable_card (
    id TEXT PRIMARY KEY,
    owner TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('focus','consulta')),
    title TEXT NOT NULL,
    position INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    period TEXT NOT NULL CHECK (period IN ('PTD','QTD')),
    cut_mode TEXT NOT NULL CHECK (cut_mode IN ('pinned','latest')),
    saved_as_of TEXT NOT NULL,
    definition TEXT NOT NULL,
    dedupe_key TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_cargable_card_owner_pos ON cargable_card(owner, position);
"""


class PanelError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


class CardNotFound(LookupError):
    """No existe O es de otro dueño: deliberadamente el mismo error, para no filtrar qué tarjetas tienen otros."""


@dataclass
class StoredCard:
    id: str
    owner: str
    kind: str
    title: str
    position: int
    created_at: str
    period: str
    cut_mode: str
    saved_as_of: str
    definition: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind,
            "title": self.title,
            "position": self.position,
            "created_at": self.created_at,
            "period": self.period,
            "cut_mode": self.cut_mode,
            "saved_as_of": self.saved_as_of,
            "definition": self.definition,
        }


def clean_title(raw: str) -> str:
    t = " ".join(str(raw or "").split())
    if not t:
        raise PanelError(422, "El título no puede estar vacío.")
    return t if len(t) <= TITLE_MAX else t[: TITLE_MAX - 1].rstrip() + "…"


def _row(r: sqlite3.Row) -> StoredCard:
    return StoredCard(
        id=r["id"], owner=r["owner"], kind=r["kind"], title=r["title"], position=r["position"],
        created_at=r["created_at"], period=r["period"], cut_mode=r["cut_mode"], saved_as_of=r["saved_as_of"],
        definition=json.loads(r["definition"]),
    )  # fmt: skip


class CargablePanelStore:
    def __init__(self, path: Path | str | None = None) -> None:
        self.path = Path(path) if path else PANEL_DB
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(_SCHEMA)
            db.commit()

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        return db

    def list(self, owner: str) -> list[StoredCard]:
        with closing(self._connect()) as db:
            rows = db.execute(
                "SELECT * FROM cargable_card WHERE owner=? ORDER BY position, created_at, id", (owner,)
            ).fetchall()
        return [_row(r) for r in rows]

    def get(self, owner: str, card_id: str) -> StoredCard:
        with closing(self._connect()) as db:
            r = db.execute("SELECT * FROM cargable_card WHERE id=? AND owner=?", (card_id, owner)).fetchone()
        if r is None:
            raise CardNotFound(card_id)
        return _row(r)

    def add(
        self,
        owner: str,
        kind: str,
        title: str,
        definition: dict[str, Any],
        *,
        period: str,
        cut_mode: str,
        saved_as_of: str,
        dedupe_key: str,
    ) -> tuple[StoredCard, bool]:
        """``(tarjeta, creada)``. Guardar dos veces lo mismo devuelve la que ya había, no una copia."""
        if kind not in KINDS:
            raise PanelError(422, f"Tipo de tarjeta no válido: {kind}")
        if cut_mode not in CUT_MODES:
            raise PanelError(422, f"Modo de corte no válido: {cut_mode}")
        if period not in ("PTD", "QTD"):
            raise PanelError(422, f"Periodo no válido: {period}")
        title = clean_title(title)
        blob = json.dumps(definition, ensure_ascii=False, sort_keys=True)
        if len(blob.encode("utf-8")) > MAX_DEFINITION_BYTES:
            raise PanelError(413, f"La definición de la tarjeta supera {MAX_DEFINITION_BYTES // 1024} KB.")
        cid = uuid.uuid4().hex
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            dup = db.execute(
                "SELECT * FROM cargable_card WHERE owner=? AND dedupe_key=?", (owner, dedupe_key)
            ).fetchone()
            if dup is not None:
                return _row(dup), False
            n = db.execute("SELECT COUNT(*) FROM cargable_card WHERE owner=?", (owner,)).fetchone()[0]
            if n >= MAX_CARDS:
                raise PanelError(409, LIMIT_REACHED)
            now = datetime.now(UTC).isoformat(timespec="microseconds")
            db.execute(
                "INSERT INTO cargable_card(id,owner,kind,title,position,created_at,period,cut_mode,saved_as_of,"
                "definition,dedupe_key) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (cid, owner, kind, title, n, now, period, cut_mode, saved_as_of, blob, dedupe_key),
            )
            db.commit()
        return self.get(owner, cid), True

    def update(
        self, owner: str, card_id: str, *, title: str | None = None, order: int | None = None,
        cut_mode: str | None = None,
    ) -> StoredCard:  # fmt: skip
        """Cambiar el título, el orden o el modo de corte. La definición no se edita: se guarda otra tarjeta."""
        if cut_mode is not None and cut_mode not in CUT_MODES:
            raise PanelError(422, f"Modo de corte no válido: {cut_mode}")
        new_title = clean_title(title) if title is not None else None
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM cargable_card WHERE id=? AND owner=?", (card_id, owner)).fetchone() is None:
                raise CardNotFound(card_id)
            if new_title is not None:
                db.execute("UPDATE cargable_card SET title=? WHERE id=? AND owner=?", (new_title, card_id, owner))
            if cut_mode is not None:
                db.execute("UPDATE cargable_card SET cut_mode=? WHERE id=? AND owner=?", (cut_mode, card_id, owner))
            if order is not None:
                ids = [
                    r[0]
                    for r in db.execute(
                        "SELECT id FROM cargable_card WHERE owner=? ORDER BY position, created_at, id", (owner,)
                    )
                ]
                ids.remove(card_id)
                ids.insert(max(0, min(order, len(ids))), card_id)
                for pos, i in enumerate(ids):
                    db.execute("UPDATE cargable_card SET position=? WHERE id=?", (pos, i))
            db.commit()
        return self.get(owner, card_id)

    def delete(self, owner: str, card_id: str) -> None:
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            cur = db.execute("DELETE FROM cargable_card WHERE id=? AND owner=?", (card_id, owner))
            if cur.rowcount == 0:
                raise CardNotFound(card_id)
            for pos, (i,) in enumerate(
                db.execute(
                    "SELECT id FROM cargable_card WHERE owner=? ORDER BY position, created_at, id", (owner,)
                ).fetchall()
            ):
                db.execute("UPDATE cargable_card SET position=? WHERE id=?", (pos, i))
            db.commit()
