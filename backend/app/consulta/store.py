"""Per-user Consulta conversation history (FR-14, ADR-0009).

`ConversationStore` is the interface (Postgres in Azure later); `SqliteConversationStore` is the local
implementation (data/consulta.sqlite, gitignored). EVERY method filters by user: a conversation owned by
someone else is indistinguishable from a missing one (NotFound -> API 404, never 403).

A turn is persisted when the question is asked (answer_md None). Once Consulta (T4) produces the answer it
calls `fill_turn`; if it cannot, `fail_turn` stores the reason. Nothing is ever invented.

Consulta v3 plumbing (design 18 §6.5, §11.3, §12.2): `turn` gains NULLABLE plan_json / state_json / outcome /
trace_id / plan_hash / engine (old rows and the v2 path leave them NULL, so nothing existing changes); shadow runs
(the legacy `shadow_turn` table stays for existing DBs; nothing writes it since ADR-0041); 👍/👎 lands in `turn_feedback`.

TRACE: REQ FR-14, FR-11, FR-13 (TDS §7 Historial por usuario); ADR-0009; ADR-0038
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import closing
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Protocol

from app.paths import DATA_DIR

DEFAULT_DB = DATA_DIR / "consulta.sqlite"
TITLE_MAX = 80
TRASH_RETENTION_DAYS = 30

_SCHEMA = """
CREATE TABLE IF NOT EXISTS conversation (
    id TEXT PRIMARY KEY,
    user TEXT NOT NULL,
    title TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    load_id TEXT,
    context TEXT NOT NULL DEFAULT '{}',
    deleted_at TEXT
);
CREATE INDEX IF NOT EXISTS ix_conversation_user_updated ON conversation(user, updated_at);
CREATE TABLE IF NOT EXISTS turn (
    id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL REFERENCES conversation(id) ON DELETE CASCADE,
    seq INTEGER NOT NULL,
    question TEXT NOT NULL,
    answer_md TEXT,
    charts_json TEXT NOT NULL DEFAULT '[]',
    components_json TEXT,
    tool_calls_json TEXT NOT NULL DEFAULT '[]',
    verified INTEGER NOT NULL DEFAULT 0,
    error TEXT,
    created_at TEXT NOT NULL,
    UNIQUE (conversation_id, seq)
);
CREATE TABLE IF NOT EXISTS shadow_turn (
    turn_id TEXT PRIMARY KEY REFERENCES turn(id) ON DELETE CASCADE,
    conversation_id TEXT NOT NULL REFERENCES conversation(id) ON DELETE CASCADE,
    user TEXT NOT NULL,
    plan_json TEXT,
    state_json TEXT,
    outcome TEXT,
    answer_hash TEXT,
    trace_id TEXT,
    error TEXT,
    ms INTEGER,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_shadow_conv ON shadow_turn(conversation_id, created_at);
CREATE TABLE IF NOT EXISTS turn_feedback (
    turn_id TEXT NOT NULL REFERENCES turn(id) ON DELETE CASCADE,
    user TEXT NOT NULL,
    rating TEXT NOT NULL CHECK (rating IN ('up','down')),
    reason TEXT,
    comment TEXT,
    trace_id TEXT,
    created_at TEXT NOT NULL,
    PRIMARY KEY (turn_id, user)
);
"""

# Nullable columns added to `turn` after the first release; (name, SQL type). Idempotent ALTERs in __init__.
_TURN_V3_COLUMNS = (
    ("plan_json", "TEXT"),  # canonical BoundTurn of the v3 answer (design §6.5)
    ("state_json", "TEXT"),  # ConversationState after the turn
    ("outcome", "TEXT"),  # verified | verified_with_assumption | clarify | honest_no | refused | failed | …
    ("trace_id", "TEXT"),  # links the turn to its trace line and to its feedback
    ("plan_hash", "TEXT"),
    (
        "superseded",
        "INTEGER",
    ),  # 1 = replaced by a later turn that re-answered its question («quitar», «empezar de cero»)
    ("engine", "TEXT"),  # which version answered: v1 | v2 | v3 (NULL = stored before the column existed)
    (
        "view_json",
        "TEXT",
    ),  # v3: {understood, assumptions, clarify_options}: what a reloaded conversation re-shows (§12.3)
)

FEEDBACK_RATINGS = ("up", "down")
FEEDBACK_REASONS = (  # design §11.3 selector
    "cifra_erronea",
    "no_responde",
    "incompleta",
    "deberia_preguntar",
    "no_deberia_preguntar",
    "lenta",
    "otro",
)


class NotFound(LookupError):
    """Conversation missing OR owned by another user (deliberately the same error)."""


@dataclass
class Turn:
    id: str
    conversation_id: str
    seq: int
    question: str
    answer_md: str | None
    charts: list[dict[str, Any]]
    tool_calls: list[dict[str, Any]]
    verified: bool
    error: str | None
    created_at: str
    components: list[dict[str, Any]] | None = None  # A2UI-style components (chart|table|kpi|alert_list)
    plan: dict[str, Any] | None = None  # v3 only: canonical BoundTurn (plan_json)
    state: dict[str, Any] | None = None  # v3 only: ConversationState after this turn (state_json)
    outcome: str | None = None
    trace_id: str | None = None
    plan_hash: str | None = None
    engine: str | None = None  # v1 | v2 | v3; None for rows stored before the column existed
    superseded: bool = False  # replaced by a later turn (never listed by `get`)
    view: dict[str, Any] | None = None  # v3 only: understood / assumptions / clarify_options of the answer


@dataclass
class Conversation:
    id: str
    user: str
    title: str
    created_at: str
    updated_at: str
    load_id: str | None
    context: dict[str, Any]
    turn_count: int = 0
    turns: list[Turn] = field(default_factory=list)
    deleted_at: str | None = None  # set = in the trash (soft delete); purged for good after 30 days


class ConversationStore(Protocol):
    def create(
        self, user: str, title: str, load_id: str | None, context: dict[str, Any] | None
    ) -> Conversation: ...
    def append_turn(
        self,
        conv_id: str,
        user: str,
        question: str,
        answer_md: str | None = None,
        charts: list[dict[str, Any]] | None = None,
        tool_calls: list[dict[str, Any]] | None = None,
        verified: bool = False,
        error: str | None = None,
        components: list[dict[str, Any]] | None = None,
    ) -> Turn: ...
    def fill_turn(
        self,
        turn_id: str,
        user: str,
        answer_md: str,
        charts: list[dict[str, Any]],
        tool_calls: list[dict[str, Any]],
        verified: bool,
        components: list[dict[str, Any]] | None = None,
        *,
        engine: str | None = None,
        plan: dict[str, Any] | None = None,
        state: dict[str, Any] | None = None,
        outcome: str | None = None,
        trace_id: str | None = None,
        plan_hash: str | None = None,
        view: dict[str, Any] | None = None,
    ) -> Turn: ...
    def fail_turn(self, turn_id: str, user: str, error: str) -> Turn: ...
    def list(self, user: str) -> list[Conversation]: ...
    def get(self, conv_id: str, user: str) -> Conversation: ...
    def rename(self, conv_id: str, user: str, title: str) -> Conversation: ...
    def delete(self, conv_id: str, user: str) -> None: ...
    def list_trash(self, user: str) -> list[Conversation]: ...
    def restore(self, conv_id: str, user: str) -> Conversation: ...
    def purge(self, conv_id: str, user: str) -> None: ...
    def last_v3_state(
        self, conv_id: str, user: str, before_seq: int | None = None
    ) -> dict[str, Any] | None: ...
    def supersede_turn(self, turn_id: str, user: str) -> None: ...
    def add_feedback(
        self, conv_id: str, turn_id: str, user: str, rating: str, reason: str | None, comment: str | None
    ) -> dict[str, Any]: ...


def make_title(question: str) -> str:
    """First question, whitespace-collapsed, truncated to 80 chars."""
    t = " ".join(question.split())
    return t if len(t) <= TITLE_MAX else t[: TITLE_MAX - 1].rstrip() + "…"


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="microseconds")


def _loads(raw: str | None) -> dict[str, Any] | None:
    return json.loads(raw) if raw else None


def _dumps(obj: Any) -> str | None:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True) if obj is not None else None


def _turn(r: sqlite3.Row) -> Turn:
    return Turn(
        id=r["id"],
        conversation_id=r["conversation_id"],
        seq=r["seq"],
        question=r["question"],
        answer_md=r["answer_md"],
        charts=json.loads(r["charts_json"]),
        tool_calls=json.loads(r["tool_calls_json"]),
        verified=bool(r["verified"]),
        error=r["error"],
        created_at=r["created_at"],
        components=json.loads(r["components_json"]) if r["components_json"] else None,
        plan=_loads(r["plan_json"]),
        state=_loads(r["state_json"]),
        outcome=r["outcome"],
        trace_id=r["trace_id"],
        plan_hash=r["plan_hash"],
        engine=r["engine"],
        view=_loads(r["view_json"]),
        superseded=bool(r["superseded"]),
    )


def _conv(r: sqlite3.Row, turns: int = 0) -> Conversation:
    return Conversation(
        id=r["id"],
        user=r["user"],
        title=r["title"],
        created_at=r["created_at"],
        updated_at=r["updated_at"],
        load_id=r["load_id"],
        context=json.loads(r["context"]),
        turn_count=turns,
        deleted_at=r["deleted_at"],
    )


class SqliteConversationStore:
    def __init__(self, path: Path | str = DEFAULT_DB) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(_SCHEMA)
            cols = {r[1] for r in db.execute("PRAGMA table_info(turn)")}
            if "components_json" not in cols:  # migration for stores created before A2UI components
                db.execute("ALTER TABLE turn ADD COLUMN components_json TEXT")
            for (
                name,
                sql_type,
            ) in _TURN_V3_COLUMNS:  # v3 plumbing (design §6.5): nullable, old rows stay valid
                if name not in cols:
                    db.execute(f"ALTER TABLE turn ADD COLUMN {name} {sql_type}")  # noqa: S608 (fixed names)
            ccols = {r[1] for r in db.execute("PRAGMA table_info(conversation)")}
            if "deleted_at" not in ccols:  # migration for stores created before the trash (soft delete)
                db.execute("ALTER TABLE conversation ADD COLUMN deleted_at TEXT")
            db.commit()
        self.purge_expired()

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        return db

    # ------------------------------------------------------------ helpers
    @staticmethod
    def _owned(
        db: sqlite3.Connection, conv_id: str, user: str, *, trashed: bool | None = False
    ) -> sqlite3.Row:
        """Owned conversation. trashed=False (default): live only; True: trashed only; None: either."""
        row = db.execute("SELECT * FROM conversation WHERE id=? AND user=?", (conv_id, user)).fetchone()
        if row is None or (trashed is not None and (row["deleted_at"] is not None) != trashed):
            raise NotFound(conv_id)
        return row

    @staticmethod
    def _owned_turn(db: sqlite3.Connection, turn_id: str, user: str) -> sqlite3.Row:
        row = db.execute(
            "SELECT t.* FROM turn t JOIN conversation c ON c.id=t.conversation_id WHERE t.id=? AND c.user=?",
            (turn_id, user),
        ).fetchone()
        if row is None:
            raise NotFound(turn_id)
        return row

    # ------------------------------------------------------------ API
    def create(
        self, user: str, title: str, load_id: str | None = None, context: dict[str, Any] | None = None
    ) -> Conversation:
        now, cid = _now(), uuid.uuid4().hex
        with closing(self._connect()) as db:
            db.execute(
                "INSERT INTO conversation(id,user,title,created_at,updated_at,load_id,context) VALUES(?,?,?,?,?,?,?)",
                (
                    cid,
                    user,
                    make_title(title),
                    now,
                    now,
                    load_id,
                    json.dumps(context or {}, ensure_ascii=False),
                ),
            )
            db.commit()
            return _conv(self._owned(db, cid, user))

    def append_turn(
        self,
        conv_id: str,
        user: str,
        question: str,
        answer_md: str | None = None,
        charts: list[dict[str, Any]] | None = None,
        tool_calls: list[dict[str, Any]] | None = None,
        verified: bool = False,
        error: str | None = None,
        components: list[dict[str, Any]] | None = None,
    ) -> Turn:
        now, tid = _now(), uuid.uuid4().hex
        with closing(self._connect()) as db:
            self._owned(db, conv_id, user)
            seq = db.execute(
                "SELECT COALESCE(MAX(seq),0)+1 FROM turn WHERE conversation_id=?", (conv_id,)
            ).fetchone()[0]
            db.execute(
                "INSERT INTO turn(id,conversation_id,seq,question,answer_md,charts_json,tool_calls_json,verified,error,created_at,components_json)"
                " VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (
                    tid,
                    conv_id,
                    seq,
                    question,
                    answer_md,
                    json.dumps(charts or [], ensure_ascii=False),
                    json.dumps(tool_calls or [], ensure_ascii=False),
                    int(verified),
                    error,
                    now,
                    json.dumps(components, ensure_ascii=False) if components is not None else None,
                ),
            )
            db.execute("UPDATE conversation SET updated_at=? WHERE id=?", (now, conv_id))
            db.commit()
            return _turn(db.execute("SELECT * FROM turn WHERE id=?", (tid,)).fetchone())

    def _update_turn(self, turn_id: str, user: str, sets: str, args: tuple) -> Turn:
        with closing(self._connect()) as db:
            row = self._owned_turn(db, turn_id, user)
            db.execute(f"UPDATE turn SET {sets} WHERE id=?", (*args, turn_id))  # noqa: S608 (fixed fragments)
            db.execute("UPDATE conversation SET updated_at=? WHERE id=?", (_now(), row["conversation_id"]))
            db.commit()
            return _turn(db.execute("SELECT * FROM turn WHERE id=?", (turn_id,)).fetchone())

    def fill_turn(
        self,
        turn_id: str,
        user: str,
        answer_md: str,
        charts: list[dict[str, Any]],
        tool_calls: list[dict[str, Any]],
        verified: bool,
        components: list[dict[str, Any]] | None = None,
        *,
        engine: str | None = None,
        plan: dict[str, Any] | None = None,
        state: dict[str, Any] | None = None,
        outcome: str | None = None,
        trace_id: str | None = None,
        plan_hash: str | None = None,
        view: dict[str, Any] | None = None,
    ) -> Turn:
        """Store the answer. The keyword-only v3 fields are optional: when all are None the row is written exactly
        as before (the v2 path), except `engine` which records who answered when the caller knows."""
        return self._update_turn(
            turn_id,
            user,
            "answer_md=?, charts_json=?, tool_calls_json=?, verified=?, components_json=?, error=NULL,"
            " plan_json=?, state_json=?, outcome=?, trace_id=?, plan_hash=?, engine=?, view_json=?",
            (
                answer_md,
                json.dumps(charts, ensure_ascii=False),
                json.dumps(tool_calls, ensure_ascii=False),
                int(verified),
                json.dumps(components, ensure_ascii=False) if components is not None else None,
                _dumps(plan),
                _dumps(state),
                outcome,
                trace_id,
                plan_hash,
                engine,
                _dumps(view),
            ),
        )

    def fail_turn(self, turn_id: str, user: str, error: str) -> Turn:
        return self._update_turn(turn_id, user, "error=?", (error,))

    def list(self, user: str) -> list[Conversation]:
        with closing(self._connect()) as db:
            rows = db.execute(
                "SELECT c.*, (SELECT COUNT(*) FROM turn t WHERE t.conversation_id=c.id) AS n"
                " FROM conversation c WHERE c.user=? AND c.deleted_at IS NULL ORDER BY c.updated_at DESC, c.rowid DESC",
                (user,),
            ).fetchall()
            return [_conv(r, r["n"]) for r in rows]

    def get(self, conv_id: str, user: str) -> Conversation:
        with closing(self._connect()) as db:
            c = _conv(self._owned(db, conv_id, user))
            c.turns = [
                _turn(r)
                for r in db.execute(
                    "SELECT * FROM turn WHERE conversation_id=? AND superseded IS NOT 1 ORDER BY seq",
                    (conv_id,),
                )
            ]
            c.turn_count = len(c.turns)
            return c

    def rename(self, conv_id: str, user: str, title: str) -> Conversation:
        with closing(self._connect()) as db:
            self._owned(db, conv_id, user)
            db.execute(
                "UPDATE conversation SET title=? WHERE id=? AND user=?", (title.strip(), conv_id, user)
            )
            db.commit()
        return self.get(conv_id, user)

    def delete(self, conv_id: str, user: str) -> None:
        """SOFT delete: moves the conversation to the trash (restorable for 30 days). Never loses data."""
        with closing(self._connect()) as db:
            self._owned(db, conv_id, user)
            db.execute("UPDATE conversation SET deleted_at=? WHERE id=? AND user=?", (_now(), conv_id, user))
            db.commit()

    def list_trash(self, user: str) -> list[Conversation]:
        with closing(self._connect()) as db:
            rows = db.execute(
                "SELECT c.*, (SELECT COUNT(*) FROM turn t WHERE t.conversation_id=c.id) AS n"
                " FROM conversation c WHERE c.user=? AND c.deleted_at IS NOT NULL"
                " ORDER BY c.deleted_at DESC, c.rowid DESC",
                (user,),
            ).fetchall()
            return [_conv(r, r["n"]) for r in rows]

    def restore(self, conv_id: str, user: str) -> Conversation:
        with closing(self._connect()) as db:
            self._owned(db, conv_id, user, trashed=True)
            db.execute("UPDATE conversation SET deleted_at=NULL WHERE id=? AND user=?", (conv_id, user))
            db.commit()
        return self.get(conv_id, user)

    def purge(self, conv_id: str, user: str) -> None:
        """HARD delete, only for a conversation that is already in the trash (a live one raises NotFound)."""
        with closing(self._connect()) as db:
            self._owned(db, conv_id, user, trashed=True)
            db.execute("DELETE FROM conversation WHERE id=? AND user=?", (conv_id, user))
            db.commit()

    # ------------------------------------------------------------ v3 state (design §6.5)
    def last_v3_state(self, conv_id: str, user: str, before_seq: int | None = None) -> dict[str, Any] | None:
        """`state_json` of the LAST live turn that carries a v3 state (v3, or v4 whichever engine answered) (None if there is none), optionally only turns before
        `before_seq` (the state a re-run turn started from). Superseded turns never count."""
        with closing(self._connect()) as db:
            self._owned(db, conv_id, user)
            row = db.execute(
                "SELECT state_json FROM turn WHERE conversation_id=? AND state_json IS NOT NULL"
                " AND superseded IS NOT 1 AND seq < ? ORDER BY seq DESC LIMIT 1",
                (conv_id, before_seq if before_seq is not None else 1 << 60),
            ).fetchone()
            return _loads(row["state_json"]) if row else None

    def supersede_turn(self, turn_id: str, user: str) -> None:
        """Marks a turn as replaced: the conversation then shows only the turn that re-answered its question."""
        with closing(self._connect()) as db:
            self._owned_turn(db, turn_id, user)
            db.execute("UPDATE turn SET superseded=1 WHERE id=?", (turn_id,))
            db.commit()

    # ------------------------------------------------------------ feedback (design §11.3)
    def add_feedback(
        self, conv_id: str, turn_id: str, user: str, rating: str, reason: str | None, comment: str | None
    ) -> dict[str, Any]:
        """One rating per (turn, user): a second call replaces the first. Linked to the turn's trace id."""
        with closing(self._connect()) as db:
            self._owned(db, conv_id, user, trashed=None)
            row = self._owned_turn(db, turn_id, user)
            if row["conversation_id"] != conv_id:
                raise NotFound(turn_id)
            now = _now()
            db.execute(
                "INSERT OR REPLACE INTO turn_feedback(turn_id,user,rating,reason,comment,trace_id,created_at)"
                " VALUES(?,?,?,?,?,?,?)",
                (turn_id, user, rating, reason, comment, row["trace_id"], now),
            )
            db.commit()
            return {
                "turn_id": turn_id,
                "rating": rating,
                "reason": reason,
                "comment": comment,
                "trace_id": row["trace_id"],
                "created_at": now,
            }

    def purge_expired(self, now: datetime | None = None) -> int:
        """Hard-delete conversations trashed more than 30 days ago (runs when the store opens)."""
        cutoff = ((now or datetime.now(UTC)) - timedelta(days=TRASH_RETENTION_DAYS)).isoformat(
            timespec="microseconds"
        )
        with closing(self._connect()) as db:
            n = db.execute(
                "DELETE FROM conversation WHERE deleted_at IS NOT NULL AND deleted_at < ?", (cutoff,)
            ).rowcount
            db.commit()
            return n
