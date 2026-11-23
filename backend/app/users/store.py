"""SQLite store of users, their blocks and the audit history (data/users.sqlite, override SPP_USERS_DB).

config/users.yaml is only the SEED: its entries are imported once, on the first use of an empty database; from then on
the database wins. On Azure the same two tables live in Postgres (ADR-0036); the GitHub login is the key (ADR-0030).
Guardrails: at least one ACTIVE admin always remains; a block may have several managers; deactivating keeps history.

TRACE: REQ FR-09; ADR-0036; ADR-0027 (roles); ADR-0030
"""

from __future__ import annotations

import json
import logging
import os
import re
import sqlite3
import threading
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from app.paths import CONFIG_DIR, DATA_DIR
from app.users.models import HistoryEntry, Perimeter, UserError, UserRecord

log = logging.getLogger(__name__)

EMAIL_DOMAIN = "@accenture.com"
LAST_ADMIN = "Debe quedar al menos un administrador activo. Nombra antes a otro administrador."
_LOGIN = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
_EMAIL = re.compile(r"^[a-z0-9][a-z0-9._+-]*@accenture\.com$")
_SCHEMA = """
CREATE TABLE IF NOT EXISTS app_user (
    login TEXT PRIMARY KEY,
    display_name TEXT NOT NULL,
    email TEXT,
    role TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1,
    blocks TEXT NOT NULL DEFAULT '[]',
    perimeters TEXT NOT NULL DEFAULT '[]',
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_by TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS user_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    login TEXT NOT NULL,
    at TEXT NOT NULL,
    by TEXT NOT NULL,
    action TEXT NOT NULL,
    before TEXT,
    after TEXT,
    reason TEXT
);
CREATE INDEX IF NOT EXISTS ix_user_history_login ON user_history(login, id);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""
SEED_ACTOR = "seed (users.yaml)"


def default_db_path() -> Path:
    env = os.environ.get("SPP_USERS_DB")
    return Path(env) if env else DATA_DIR / "users.sqlite"


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def valid_blocks() -> list[str]:
    """Responsable blocks, in selector order (config/lenses.yaml `lenses.responsable.block_order`)."""
    cfg = yaml.safe_load((CONFIG_DIR / "lenses.yaml").read_text(encoding="utf-8")) or {}
    return [str(b).upper() for b in (cfg.get("lenses", {}).get("responsable", {}).get("block_order") or [])]


def normalise_login(raw: str) -> str:
    return str(raw or "").strip().lower()


def validate_fields(
    login: str | None, display_name: str, email: str | None, blocks: list[str], perimeters: list[Perimeter]
) -> tuple[str | None, str | None, list[str]]:
    """(login, email, blocks) normalised, or UserError 422 with Spanish messages per field."""
    issues: list[tuple[str, str]] = []
    if login is not None:
        login = normalise_login(login)
        if not _LOGIN.match(login):
            issues.append(
                ("login", "El usuario solo admite letras, números, punto, guion y guion bajo (máx. 64).")
            )
    if len(display_name.strip()) < 2:
        issues.append(("display_name", "Escribe el nombre (mínimo 2 caracteres)."))
    em = (email or "").strip().lower() or None
    if em is not None and not _EMAIL.match(em):
        issues.append(("email", f"El email debe ser una dirección {EMAIL_DOMAIN} válida."))
    allowed = valid_blocks()
    bad = [b for b in blocks if str(b).upper() not in allowed]
    if bad:
        issues.append(
            ("blocks", f"Bloque no válido: {', '.join(map(str, bad))}. Los bloques son {', '.join(allowed)}.")
        )
    for p in perimeters:
        if any(c in s for s in (p.key, p.value, p.lens or "") for c in ":\r\n"):
            issues.append(("perimeters", "Un perímetro no admite los caracteres «:» ni saltos de línea."))
            break
    if issues:
        raise UserError(422, "Revisa los datos del usuario.", issues)
    return login, em, list(dict.fromkeys(str(b).upper() for b in blocks))


def _row_to_record(r: sqlite3.Row) -> UserRecord:
    return UserRecord(
        login=r["login"], display_name=r["display_name"], email=r["email"], role=r["role"], active=bool(r["active"]),
        blocks=json.loads(r["blocks"]), perimeters=[Perimeter(**p) for p in json.loads(r["perimeters"])],
        created_by=r["created_by"], created_at=r["created_at"], updated_by=r["updated_by"], updated_at=r["updated_at"],
    )  # fmt: skip


def snapshot(u: UserRecord) -> dict[str, Any]:
    """The audited part of a record (no timestamps)."""
    return {
        "display_name": u.display_name, "email": u.email, "role": u.role, "active": u.active,
        "blocks": list(u.blocks), "perimeters": [p.model_dump() for p in u.perimeters],
    }  # fmt: skip


def _yaml_path() -> Path:
    from app.api import identity  # noqa: PLC0415  (lazy: identity imports this package)

    return identity.USERS_YAML


def _perimeters_from_yaml(entry: dict[str, Any]) -> tuple[list[str], list[Perimeter]]:
    """(blocks, perimeters) of one users.yaml entry: `block`, `lens` (ADR-0029) and `perimeter` (ADR-0033)."""
    raw = entry.get("perimeter")
    if raw is None:
        raw = (
            [f"block:{entry['block']}"]
            if entry.get("block")
            else ([f"lens:{entry['lens']}"] if entry.get("lens") else [])
        )
    raw = [raw] if isinstance(raw, str) else list(raw)
    allowed, blocks, per = valid_blocks(), [], []
    for e in map(str, raw):
        e = e.strip()
        if e.lower() == "all":
            per.append(Perimeter(key="all"))
        elif ":" in e:
            kind, value = (s.strip() for s in e.split(":", 1))
            kind = kind.lower()
            if kind == "block" and value.upper() in allowed:
                blocks.append(value.upper())
            elif kind == "lens" and value:
                per.append(Perimeter(lens=value.lower()))
            elif kind in ("cluster", "client", "path") and value:
                per.append(Perimeter(key=kind, value=value.lower()))
            else:
                log.warning("users.yaml: perimeter entry ignored: %r", e)
    return list(dict.fromkeys(blocks)), per


class UserStore:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or default_db_path()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        with closing(self._conn()) as c:
            c.executescript(_SCHEMA)
        self._seed()

    def _conn(self) -> sqlite3.Connection:
        c = sqlite3.connect(self.path, timeout=10)
        c.row_factory = sqlite3.Row
        return c

    # --- seed ------------------------------------------------------------------------------------------------------
    def _seed(self) -> None:
        """Import config/users.yaml once. The database wins afterwards (an admin edits it in Usuarios y bloques)."""
        with self._lock, closing(self._conn()) as c:
            if c.execute("SELECT 1 FROM meta WHERE key='seeded'").fetchone():
                return
            path = _yaml_path()
            cfg = (yaml.safe_load(path.read_text(encoding="utf-8")) or {}) if path.exists() else {}
            users = {str(k).strip().lower(): (v or {}) for k, v in (cfg.get("users") or {}).items()}
            admins = {str(n).strip().lower() for n in cfg.get("admins", []) if str(n).strip()}
            now = _now()
            for login in sorted(set(users) | admins):
                entry = users.get(login, {})
                role = (
                    entry.get("role")
                    if entry.get("role") in ("admin", "viewer")
                    else ("admin" if login in admins else "viewer")
                )
                blocks, per = _perimeters_from_yaml(entry)
                email = str(entry.get("email") or "").strip().lower() or None
                if email and not _EMAIL.match(email):
                    log.warning("users.yaml: email of %s is not %s, ignored", login, EMAIL_DOMAIN)
                    email = None
                rec = UserRecord(
                    login=login, display_name=str(entry.get("display_name") or login), email=email, role=role, active=True,
                    blocks=blocks, perimeters=per, created_by=SEED_ACTOR, created_at=now, updated_by=SEED_ACTOR, updated_at=now,
                )  # fmt: skip
                self._insert(c, rec)
                self._log(c, login, SEED_ACTOR, "seed", None, snapshot(rec), None, now)
            c.execute("INSERT INTO meta(key, value) VALUES ('seeded', ?)", (now,))
            c.commit()

    # --- reads -----------------------------------------------------------------------------------------------------
    def get(self, login: str) -> UserRecord | None:
        with closing(self._conn()) as c:
            r = c.execute("SELECT * FROM app_user WHERE login=?", (normalise_login(login),)).fetchone()
        return _row_to_record(r) if r else None

    def list(self) -> list[UserRecord]:
        with closing(self._conn()) as c:
            rows = c.execute(
                "SELECT * FROM app_user ORDER BY active DESC, display_name COLLATE NOCASE, login"
            ).fetchall()
        return [_row_to_record(r) for r in rows]

    def history(self, login: str) -> list[HistoryEntry]:
        with closing(self._conn()) as c:
            rows = c.execute(
                "SELECT * FROM user_history WHERE login=? ORDER BY id DESC", (normalise_login(login),)
            ).fetchall()
        return [
            HistoryEntry(
                id=r["id"], login=r["login"], at=r["at"], by=r["by"], action=r["action"],
                before=json.loads(r["before"]) if r["before"] else None,
                after=json.loads(r["after"]) if r["after"] else None, reason=r["reason"],
            )
            for r in rows
        ]  # fmt: skip

    # --- writes ----------------------------------------------------------------------------------------------------
    @staticmethod
    def _insert(c: sqlite3.Connection, u: UserRecord) -> None:
        c.execute(
            "INSERT INTO app_user(login, display_name, email, role, active, blocks, perimeters, created_by, created_at,"
            " updated_by, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (u.login, u.display_name, u.email, u.role, int(u.active), json.dumps(u.blocks),
             json.dumps([p.model_dump() for p in u.perimeters]), u.created_by, u.created_at, u.updated_by, u.updated_at),
        )  # fmt: skip

    @staticmethod
    def _log(
        c: sqlite3.Connection,
        login: str,
        by: str,
        action: str,
        before: Any,
        after: Any,
        reason: str | None,
        at: str,
    ) -> None:
        c.execute(
            "INSERT INTO user_history(login, at, by, action, before, after, reason) VALUES (?,?,?,?,?,?,?)",
            (login, at, by, action, json.dumps(before) if before is not None else None,
             json.dumps(after) if after is not None else None, (reason or "").strip() or None),
        )  # fmt: skip

    @staticmethod
    def _guard_last_admin(c: sqlite3.Connection, old: UserRecord, new_role: str, new_active: bool) -> None:
        was, will = old.role == "admin" and old.active, new_role == "admin" and new_active
        if was and not will:
            others = c.execute(
                "SELECT COUNT(*) FROM app_user WHERE role='admin' AND active=1 AND login<>?", (old.login,)
            ).fetchone()[0]
            if others == 0:
                raise UserError(409, LAST_ADMIN)

    def create(
        self, login: str, display_name: str, email: str | None, role: str, blocks: list[str],
        perimeters: list[Perimeter], actor: str, reason: str | None = None,
    ) -> UserRecord:  # fmt: skip
        login_n, email_n, blocks_n = validate_fields(login, display_name, email, blocks, perimeters)
        if email_n is None:
            raise UserError(
                422,
                "Revisa los datos del usuario.",
                [("email", f"Indica el email {EMAIL_DOMAIN} del usuario.")],
            )
        assert login_n is not None  # noqa: S101
        now = _now()
        rec = UserRecord(
            login=login_n, display_name=display_name.strip(), email=email_n, role=role, active=True, blocks=blocks_n,  # type: ignore[arg-type]
            perimeters=perimeters, created_by=actor, created_at=now, updated_by=actor, updated_at=now,
        )  # fmt: skip
        with self._lock, closing(self._conn()) as c:
            if c.execute("SELECT 1 FROM app_user WHERE login=?", (login_n,)).fetchone():
                raise UserError(
                    409, f"Ya existe el usuario «{login_n}».", [("login", "Ese usuario ya existe.")]
                )
            self._insert(c, rec)
            self._log(c, login_n, actor, "create", None, snapshot(rec), reason, now)
            c.commit()
        return rec

    def update(
        self, login: str, actor: str, reason: str | None = None, *, display_name: str | None = None,
        email: str | None = None, set_email: bool = False, role: str | None = None, blocks: list[str] | None = None,
        perimeters: list[Perimeter] | None = None,
    ) -> UserRecord:  # fmt: skip
        with self._lock, closing(self._conn()) as c:
            old = self._must(c, login)
            new_name = old.display_name if display_name is None else display_name
            new_email = email if set_email else old.email
            new_blocks = old.blocks if blocks is None else blocks
            new_per = old.perimeters if perimeters is None else perimeters
            _, em, bl = validate_fields(None, new_name, new_email, new_blocks, new_per)
            new_role = role or old.role
            self._guard_last_admin(c, old, new_role, old.active)
            now = _now()
            new = old.model_copy(update={
                "display_name": new_name.strip(), "email": em, "role": new_role, "blocks": bl,
                "perimeters": list(new_per), "updated_by": actor, "updated_at": now,
            })  # fmt: skip
            if snapshot(new) == snapshot(old):
                return old
            c.execute(
                "UPDATE app_user SET display_name=?, email=?, role=?, blocks=?, perimeters=?, updated_by=?, updated_at=? WHERE login=?",
                (new.display_name, new.email, new.role, json.dumps(new.blocks), json.dumps([p.model_dump() for p in new.perimeters]),
                 actor, now, old.login),
            )  # fmt: skip
            self._log(c, old.login, actor, "update", snapshot(old), snapshot(new), reason, now)
            c.commit()
        return new

    def set_active(self, login: str, active: bool, actor: str, reason: str | None = None) -> UserRecord:
        with self._lock, closing(self._conn()) as c:
            old = self._must(c, login)
            if old.active == active:
                return old
            self._guard_last_admin(c, old, old.role, active)
            now = _now()
            new = old.model_copy(update={"active": active, "updated_by": actor, "updated_at": now})
            c.execute(
                "UPDATE app_user SET active=?, updated_by=?, updated_at=? WHERE login=?",
                (int(active), actor, now, old.login),
            )
            self._log(
                c,
                old.login,
                actor,
                "activate" if active else "deactivate",
                snapshot(old),
                snapshot(new),
                reason,
                now,
            )
            c.commit()
        return new

    @staticmethod
    def _must(c: sqlite3.Connection, login: str) -> UserRecord:
        r = c.execute("SELECT * FROM app_user WHERE login=?", (normalise_login(login),)).fetchone()
        if not r:
            raise UserError(404, "Usuario no encontrado")
        return _row_to_record(r)


_stores: dict[str, UserStore] = {}
_stores_lock = threading.Lock()


def get_store() -> UserStore:
    """One store per database path (tests switch SPP_USERS_DB per test)."""
    path = default_db_path()
    key = str(path)
    with _stores_lock:
        if key not in _stores or not path.exists():
            _stores[key] = UserStore(path)
        return _stores[key]
