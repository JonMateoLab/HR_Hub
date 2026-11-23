"""ConversationStore: nullable components_json (A2UI-style components) and migration of pre-existing stores.

TRACE: REQ FR-13, FR-14 (TDS §7); ADR-0007, ADR-0009
"""

from __future__ import annotations

import sqlite3

from app.consulta.store import SqliteConversationStore


def test_components_roundtrip_and_default_none(tmp_path):
    s = SqliteConversationStore(tmp_path / "c.sqlite")
    c = s.create("alice", "q", None, {})
    t = s.append_turn(c.id, "alice", "q")
    assert t.components is None
    comps = [{"id": "tb_1", "type": "table"}]
    f = s.fill_turn(t.id, "alice", "ok", [], [], True, comps)
    assert f.components == comps
    assert s.get(c.id, "alice").turns[0].components == comps


def test_old_store_without_column_is_migrated(tmp_path):
    p = tmp_path / "old.sqlite"
    SqliteConversationStore(p)
    with sqlite3.connect(p) as db:
        db.execute("ALTER TABLE turn DROP COLUMN components_json")
    s = SqliteConversationStore(p)  # re-open: migration adds the column
    c = s.create("alice", "q", None, {})
    t = s.append_turn(c.id, "alice", "q", components=[{"id": "x"}])
    assert t.components == [{"id": "x"}]
