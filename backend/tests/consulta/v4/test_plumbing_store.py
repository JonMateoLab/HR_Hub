"""v3 plumbing: store migration, v3 columns, shadow_turn and turn_feedback. TRACE: ADR-0038, design 18 §6.5/§11.3/§12.2."""

from __future__ import annotations

import sqlite3

import pytest

from app.consulta.store import NotFound, SqliteConversationStore

OLD_SCHEMA = """
CREATE TABLE conversation (id TEXT PRIMARY KEY, user TEXT NOT NULL, title TEXT NOT NULL, created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL, load_id TEXT, context TEXT NOT NULL DEFAULT '{}');
CREATE TABLE turn (id TEXT PRIMARY KEY, conversation_id TEXT NOT NULL REFERENCES conversation(id) ON DELETE CASCADE,
  seq INTEGER NOT NULL, question TEXT NOT NULL, answer_md TEXT, charts_json TEXT NOT NULL DEFAULT '[]',
  tool_calls_json TEXT NOT NULL DEFAULT '[]', verified INTEGER NOT NULL DEFAULT 0, error TEXT, created_at TEXT NOT NULL,
  UNIQUE (conversation_id, seq));
INSERT INTO conversation VALUES ('c1','alice','vieja','2026-01-01','2026-01-01',NULL,'{}');
INSERT INTO turn(id,conversation_id,seq,question,answer_md,verified,created_at)
  VALUES ('t1','c1',1,'¿cómo va LS?','LS va bien',1,'2026-01-01');
"""


def _cols(path, table="turn"):
    with sqlite3.connect(path) as db:
        return {r[1] for r in db.execute(f"PRAGMA table_info({table})")}


def test_migration_is_idempotent_and_old_rows_keep_working(tmp_path):
    path = tmp_path / "old.sqlite"
    with sqlite3.connect(path) as db:
        db.executescript(OLD_SCHEMA)
    for _ in range(3):  # opening again and again must not fail nor duplicate anything
        store = SqliteConversationStore(path)
    assert {"plan_json", "state_json", "outcome", "trace_id", "plan_hash", "engine"} <= _cols(path)
    (t,) = store.get("c1", "alice").turns
    assert t.answer_md == "LS va bien" and t.verified is True
    assert t.plan is None and t.state is None and t.engine is None and t.outcome is None


def test_v2_fill_writes_what_it_always_wrote(tmp_path):
    store = SqliteConversationStore(tmp_path / "c.sqlite")
    c = store.create("alice", "q", None, None)
    t = store.append_turn(c.id, "alice", "q")
    f = store.fill_turn(t.id, "alice", "ok", [], [{"tool": "x"}], True, [{"id": "k"}])
    assert (f.answer_md, f.verified, f.components, f.tool_calls) == (
        "ok",
        True,
        [{"id": "k"}],
        [{"tool": "x"}],
    )
    assert f.plan is None and f.state is None and f.engine is None


def test_v3_columns_roundtrip_and_last_v3_state(tmp_path):
    store = SqliteConversationStore(tmp_path / "c.sqlite")
    c = store.create("alice", "q", None, None)
    assert store.last_v3_state(c.id, "alice") is None
    t1 = store.append_turn(c.id, "alice", "uno")
    store.fill_turn(
        t1.id, "alice", "a", [], [], True, [], engine="v3", plan={"k": 1}, state={"focus": "LS"},
        outcome="verified", trace_id="tr-1", plan_hash="h1",
    )  # fmt: skip
    t2 = store.append_turn(c.id, "alice", "dos")
    store.fill_turn(
        t2.id, "alice", "b", [], [], True, [], engine="v2"
    )  # a v2 turn later does not erase v3 state
    got = store.get(c.id, "alice")
    assert [t.engine for t in got.turns] == ["v3", "v2"]
    assert (
        got.turns[0].plan == {"k": 1} and got.turns[0].trace_id == "tr-1" and got.turns[0].plan_hash == "h1"
    )
    assert store.last_v3_state(c.id, "alice") == {"focus": "LS"}
    with pytest.raises(NotFound):
        store.last_v3_state(c.id, "mallory")


def test_feedback_upsert_links_trace_and_is_owner_scoped(tmp_path):
    store = SqliteConversationStore(tmp_path / "c.sqlite")
    c = store.create("alice", "q", None, None)
    t = store.append_turn(c.id, "alice", "q")
    store.fill_turn(t.id, "alice", "a", [], [], True, [], engine="v3", trace_id="tr-9")
    r = store.add_feedback(c.id, t.id, "alice", "down", "cifra_erronea", "no cuadra")
    assert r["trace_id"] == "tr-9" and r["rating"] == "down"
    store.add_feedback(c.id, t.id, "alice", "up", None, None)  # replaces, does not duplicate
    with sqlite3.connect(store.path) as db:
        rows = db.execute("SELECT rating, reason FROM turn_feedback").fetchall()
    assert rows == [("up", None)]
    with pytest.raises(NotFound):
        store.add_feedback(c.id, t.id, "mallory", "up", None, None)
    c2 = store.create("alice", "otra", None, None)
    with pytest.raises(NotFound):  # turn of another conversation
        store.add_feedback(c2.id, t.id, "alice", "up", None, None)
