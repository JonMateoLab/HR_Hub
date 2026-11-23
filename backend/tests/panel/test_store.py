"""Mi panel store (ADR-0042): per-user cards, definition not snapshot, limits, reorder. SYNTHETIC identifiers only."""

from __future__ import annotations

import pytest

from app.panel.store import LIMIT_REACHED, CardNotFound, PanelError, PanelStore

PLAN = {"type": "query", "steps": [{"id": "s1", "output": "valor", "measures": [{"key": "Revenue"}]}]}


def _add(st: PanelStore, owner: str, title: str = "t", key: str | None = None, **kw):
    return st.add(
        owner,
        "consulta",
        title,
        {"question": title},
        {"plan": PLAN, "question": title},
        dedupe_key=key or title,
        **kw,
    )


@pytest.fixture()
def store(tmp_path) -> PanelStore:
    return PanelStore(tmp_path / "c.sqlite")


def test_crud_roundtrip_keeps_the_definition_not_a_snapshot(store):
    card, created = _add(store, "alice", "Revenue por cliente")
    assert created and card.owner == "alice" and card.position == 0
    got = store.get("alice", card.id)
    assert got.definition["plan"] == PLAN and got.kind == "consulta"
    assert "components" not in got.definition and "figures" not in got.definition
    renamed = store.update("alice", card.id, title="Mi título")
    assert renamed.title == "Mi título"
    store.delete("alice", card.id)
    assert store.list("alice") == []


def test_users_never_see_each_others_cards(store):
    a, _ = _add(store, "alice", "a")
    _add(store, "bob", "b")
    assert [c.title for c in store.list("alice")] == ["a"]
    assert [c.title for c in store.list("bob")] == ["b"]
    for op in (
        lambda: store.get("bob", a.id),
        lambda: store.update("bob", a.id, title="x"),
        lambda: store.delete("bob", a.id),
    ):
        with pytest.raises(CardNotFound):
            op()
    assert store.get("alice", a.id).title == "a"


def test_pinning_the_same_definition_twice_returns_the_existing_card(store):
    c1, created1 = _add(store, "alice", "x", key="k")
    c2, created2 = _add(store, "alice", "y", key="k")
    assert created1 and not created2 and c1.id == c2.id and len(store.list("alice")) == 1
    _, created3 = _add(store, "bob", "x", key="k")  # the key is per user
    assert created3


def test_limit_of_50_cards_per_user(store):
    for i in range(50):
        _add(store, "alice", f"c{i}")
    with pytest.raises(PanelError) as e:
        _add(store, "alice", "one more")
    assert e.value.status == 409 and e.value.message == LIMIT_REACHED
    _add(store, "bob", "fine")  # another user is not affected


def test_a_definition_over_the_size_limit_is_refused(store):
    big = {"plan": {"x": "y" * 20_000}}
    with pytest.raises(PanelError) as e:
        store.add("alice", "consulta", "t", {}, big, dedupe_key="big")
    assert e.value.status == 413


def test_reorder_moves_a_card_and_renumbers(store):
    ids = [_add(store, "alice", f"c{i}")[0].id for i in range(4)]
    store.update("alice", ids[3], order=0)
    assert [c.title for c in store.list("alice")] == ["c3", "c0", "c1", "c2"]
    store.update("alice", ids[3], order=99)  # clamped to the end
    assert [c.title for c in store.list("alice")] == ["c0", "c1", "c2", "c3"]
    assert [c.position for c in store.list("alice")] == [0, 1, 2, 3]
    store.delete("alice", ids[0])
    assert [c.position for c in store.list("alice")] == [0, 1, 2]


def test_the_title_is_trimmed_and_never_empty(store):
    c, _ = _add(store, "alice", "t")
    with pytest.raises(PanelError) as e:
        store.update("alice", c.id, title="   ")
    assert e.value.status == 422
    assert store.update("alice", c.id, title="  hola  ").title == "hola"
    assert len(store.update("alice", c.id, title="x" * 500).title) <= 120


def test_width_defaults_to_full_and_can_be_changed(store):
    card, _ = _add(store, "alice", "w")
    assert card.width == "full"
    assert store.update("alice", card.id, width="half").width == "half"
    assert store.get("alice", card.id).width == "half"
    with pytest.raises(PanelError):
        store.update("alice", card.id, width="third")


def test_width_column_is_added_to_a_pre_existing_table(tmp_path):
    import sqlite3

    p = tmp_path / "old.sqlite"
    db = sqlite3.connect(p)
    db.executescript(
        "CREATE TABLE panel_card (id TEXT PRIMARY KEY, owner TEXT NOT NULL, kind TEXT NOT NULL,"
        " title TEXT NOT NULL, position INTEGER NOT NULL, created_at TEXT NOT NULL, source TEXT NOT NULL,"
        " definition TEXT NOT NULL, dedupe_key TEXT NOT NULL);"
        "INSERT INTO panel_card VALUES('a','alice','consulta','t',0,'2026-01-01','{}','{}','k');"
    )
    db.commit()
    db.close()
    st = PanelStore(p)
    assert st.get("alice", "a").width == "full"
    assert st.update("alice", "a", width="half").width == "half"
