"""ConversationStore: per-user isolation, cascade, persistence, titles. TRACE: FR-14, ADR-0009, TC-FR14-store."""

from __future__ import annotations

import pytest

from app.consulta.store import NotFound, SqliteConversationStore, make_title


@pytest.fixture()
def store(tmp_path):
    return SqliteConversationStore(tmp_path / "c.sqlite")


def test_isolation_between_users(store):
    c = store.create("alice", "q", None, {})
    store.append_turn(c.id, "alice", "q")
    assert [x.id for x in store.list("alice")] == [c.id]
    assert store.list("bob") == []
    for call in (
        lambda: store.get(c.id, "bob"),
        lambda: store.rename(c.id, "bob", "x"),
        lambda: store.delete(c.id, "bob"),
        lambda: store.restore(c.id, "bob"),
        lambda: store.purge(c.id, "bob"),
        lambda: store.append_turn(c.id, "bob", "intruso"),
    ):
        with pytest.raises(NotFound):
            call()
    assert store.get(c.id, "alice").title == "q"  # untouched
    assert store.get(c.id, "alice").turn_count == 1


def test_turn_updates_are_user_scoped(store):
    c = store.create("alice", "q", None, {})
    t = store.append_turn(c.id, "alice", "q")
    with pytest.raises(NotFound):
        store.fill_turn(t.id, "bob", "x", [], [], True)
    with pytest.raises(NotFound):
        store.fail_turn(t.id, "bob", "x")


def test_delete_is_soft_and_keeps_turns(store):
    c = store.create("alice", "q", None, {})
    store.append_turn(c.id, "alice", "q")
    store.delete(c.id, "alice")
    with pytest.raises(NotFound):
        store.get(c.id, "alice")
    assert store.list("alice") == []
    assert [x.id for x in store.list_trash("alice")] == [c.id]
    assert store.list_trash("alice")[0].deleted_at is not None
    assert store.list_trash("bob") == []
    assert _count(store, "turn") == 1  # nothing lost
    with pytest.raises(NotFound):  # a trashed conversation cannot be written to or deleted twice
        store.append_turn(c.id, "alice", "x")
    with pytest.raises(NotFound):
        store.delete(c.id, "alice")


def _count(store, table):
    import sqlite3

    with sqlite3.connect(store.path) as db:
        return db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]  # noqa: S608


def test_restore_returns_conversation_with_turns(store):
    c = store.create("alice", "q", None, {})
    store.append_turn(c.id, "alice", "q")
    with pytest.raises(NotFound):  # restoring a live one is not a thing
        store.restore(c.id, "alice")
    store.delete(c.id, "alice")
    got = store.restore(c.id, "alice")
    assert got.deleted_at is None and got.turn_count == 1
    assert [x.id for x in store.list("alice")] == [c.id] and store.list_trash("alice") == []


def test_purge_only_when_trashed_and_cascades(store):
    c = store.create("alice", "q", None, {})
    store.append_turn(c.id, "alice", "q")
    with pytest.raises(NotFound):  # live conversations cannot be hard-deleted
        store.purge(c.id, "alice")
    assert store.get(c.id, "alice").turn_count == 1
    store.delete(c.id, "alice")
    store.purge(c.id, "alice")
    assert (
        store.list_trash("alice") == [] and _count(store, "conversation") == 0 and _count(store, "turn") == 0
    )


def test_expired_trash_is_purged_on_open(tmp_path):
    import sqlite3
    from datetime import UTC, datetime, timedelta

    p = tmp_path / "c.sqlite"
    s1 = SqliteConversationStore(p)
    old = s1.create("alice", "viejo", None, {})
    recent = s1.create("alice", "reciente", None, {})
    live = s1.create("alice", "vivo", None, {})
    for c in (old, recent):
        s1.delete(c.id, "alice")
    with sqlite3.connect(p) as db:
        db.execute(
            "UPDATE conversation SET deleted_at=? WHERE id=?",
            ((datetime.now(UTC) - timedelta(days=31)).isoformat(), old.id),
        )
        db.execute(
            "UPDATE conversation SET deleted_at=? WHERE id=?",
            ((datetime.now(UTC) - timedelta(days=29)).isoformat(), recent.id),
        )
    s2 = SqliteConversationStore(p)
    assert [c.id for c in s2.list_trash("alice")] == [recent.id]
    assert [c.id for c in s2.list("alice")] == [live.id]


def test_migrates_store_without_deleted_at(tmp_path):
    import sqlite3

    p = tmp_path / "old.sqlite"
    with sqlite3.connect(p) as db:
        db.executescript(
            "CREATE TABLE conversation (id TEXT PRIMARY KEY, user TEXT NOT NULL, title TEXT NOT NULL,"
            " created_at TEXT NOT NULL, updated_at TEXT NOT NULL, load_id TEXT, context TEXT NOT NULL DEFAULT '{}');"
            "INSERT INTO conversation VALUES('x','alice','previo','t','t',NULL,'{}');"
        )
    s = SqliteConversationStore(p)
    assert [c.title for c in s.list("alice")] == ["previo"]
    s.delete("x", "alice")
    assert [c.id for c in s.list_trash("alice")] == ["x"]


def test_db_path_env_override(monkeypatch, tmp_path):
    from app.api.state import AppState

    monkeypatch.setenv("SPP_CONVERSATIONS_DB", str(tmp_path / "iso.sqlite"))
    assert AppState().conversations_db == tmp_path / "iso.sqlite"


def test_persists_across_reopen(tmp_path):
    p = tmp_path / "c.sqlite"
    s1 = SqliteConversationStore(p)
    c = s1.create("alice", "hola", "load-1", {"lens": "ls"})
    t = s1.append_turn(c.id, "alice", "hola")
    s1.fill_turn(t.id, "alice", "**ok**", [{"id": "c1"}], [{"tool": "get_kpis"}], True)
    s2 = SqliteConversationStore(p)
    got = s2.get(c.id, "alice")
    assert got.load_id == "load-1" and got.context == {"lens": "ls"}
    (turn,) = got.turns
    assert (turn.answer_md, turn.charts, turn.tool_calls, turn.verified, turn.error) == (
        "**ok**",
        [{"id": "c1"}],
        [{"tool": "get_kpis"}],
        True,
        None,
    )


def test_title_truncated_to_80():
    q = "x" * 200
    assert len(make_title(q)) == 80
    assert make_title("  una   pregunta \n corta ") == "una pregunta corta"


def test_seq_increments_and_list_orders_by_recent(store):
    a = store.create("alice", "a", None, {})
    b = store.create("alice", "b", None, {})
    assert [store.append_turn(a.id, "alice", f"q{i}").seq for i in range(3)] == [1, 2, 3]
    assert [c.id for c in store.list("alice")] == [a.id, b.id]  # a was touched last
    assert store.list("alice")[0].turn_count == 3


def test_fail_turn_keeps_question_without_answer(store):
    c = store.create("alice", "q", None, {})
    t = store.append_turn(c.id, "alice", "q")
    store.fail_turn(t.id, "alice", "boom")
    got = store.get(c.id, "alice").turns[0]
    assert got.answer_md is None and got.error == "boom" and got.verified is False
