"""/api/inbox, SYNTHETIC: list + unread count, read, read-all, dismiss, preferences (perimeter, mute, email off),
per-user isolation and the contract of the response models. Candidates are invented; users come from a dependency override.

TRACE: REQ FR-15; ADR-0033; ADR-0029 (amended)
"""

from __future__ import annotations

import pytest

from app.api.identity import User, current_user
from app.inbox import service as S
from tests.inbox.test_inbox import CANDS


def as_user(client, login: str, role="viewer"):
    client.app.dependency_overrides[current_user] = lambda: User(user=login, source="local", role=role)


@pytest.fixture()
def api(synthetic_client, synthetic_state, tmp_path, monkeypatch):
    synthetic_state.inbox_db = tmp_path / "inbox.sqlite"
    monkeypatch.setattr(S, "candidates", lambda state: CANDS)
    monkeypatch.setattr(
        "app.inbox.perimeter.granted_perimeter",
        lambda login: {"ana": ["all"], "bob": ["block:NS"]}.get(login, []),
    )
    as_user(synthetic_client, "ana")
    return synthetic_client


def test_list_and_unread_count(api):
    r = api.get("/api/inbox")
    assert r.status_code == 200
    body = r.json()
    assert body["unread_count"] == 4 and len(body["items"]) == 4 and body["total"] == 4
    it = body["items"][0]
    assert it["status"] == "unread" and it["severity"] == "ALERTA"
    assert {
        "id",
        "alert_id",
        "rule_id",
        "rule",
        "location",
        "block",
        "drill_link",
        "load_id",
        "period_label",
    } <= set(it)
    assert it["block"] == "NS" and it["rule_id"] == "sales-vs-plan"
    assert api.get("/api/inbox").json()["unread_count"] == 4  # polling again never repeats anything


def test_read_then_filters(api):
    items = api.get("/api/inbox").json()["items"]
    assert api.post(f"/api/inbox/{items[0]['id']}/read").json()["unread_count"] == 3
    assert [i["status"] for i in api.get("/api/inbox", params={"status": "read"}).json()["items"]] == ["read"]
    assert len(api.get("/api/inbox", params={"status": "unread"}).json()["items"]) == 3
    assert len(api.get("/api/inbox", params={"block": "JMP"}).json()["items"]) == 1
    assert len(api.get("/api/inbox", params={"rule": "missing-rev"}).json()["items"]) == 1
    assert len(api.get("/api/inbox", params={"limit": 2}).json()["items"]) == 2
    assert api.get("/api/inbox", params={"limit": 2}).json()["total"] == 4


def test_read_all_and_dismiss(api):
    items = api.get("/api/inbox").json()["items"]
    assert api.post(f"/api/inbox/{items[1]['id']}/dismiss").json()["unread_count"] == 3
    assert len(api.get("/api/inbox").json()["items"]) == 3  # dismissed leave the default list
    assert api.post("/api/inbox/read-all").json()["unread_count"] == 0
    assert len(api.get("/api/inbox", params={"status": "dismissed"}).json()["items"]) == 1


def test_unknown_item_is_404(api):
    assert api.post("/api/inbox/deadbeef/read").status_code == 404
    assert api.post("/api/inbox/deadbeef/dismiss").status_code == 404


def test_preferences_default_and_mute(api):
    p = api.get("/api/inbox/preferences").json()
    assert p["email_digest"] is False and p["muted_rules"] == [] and p["perimeter"] == ["all"]
    assert p["allowed_perimeter"] == ["all"]
    api.get("/api/inbox")
    r = api.put("/api/inbox/preferences", json={"muted_rules": ["sales-vs-plan"]})
    assert r.status_code == 200 and r.json()["muted_rules"] == ["sales-vs-plan"]
    body = api.get("/api/inbox").json()
    assert body["unread_count"] == 3 and all(i["rule_id"] != "sales-vs-plan" for i in body["items"])
    assert p["email_digest"] is False
    api.put("/api/inbox/preferences", json={"muted_rules": []})
    assert api.get("/api/inbox").json()["unread_count"] == 4


def test_preferences_perimeter_subscription(api):
    api.get("/api/inbox")
    assert api.put("/api/inbox/preferences", json={"perimeter": ["block:JMP"]}).json()["perimeter"] == [
        "block:JMP"
    ]
    assert [i["block"] for i in api.get("/api/inbox").json()["items"]] == ["JMP"]
    assert api.put("/api/inbox/preferences", json={"perimeter": ["bogus"]}).status_code == 422
    assert (
        api.put("/api/inbox/preferences", json={"perimeter": None, "email_digest": True}).json()[
            "email_digest"
        ]
        is True
    )


def test_cannot_subscribe_beyond_the_grant(api):
    as_user(api, "bob")
    assert api.get("/api/inbox").json()["unread_count"] == 1  # bob: block NS only
    assert api.put("/api/inbox/preferences", json={"perimeter": ["block:JMP"]}).status_code == 422
    assert api.put("/api/inbox/preferences", json={"perimeter": ["all"]}).status_code == 422
    assert api.put("/api/inbox/preferences", json={"perimeter": ["block:NS"]}).status_code == 200


def test_user_without_perimeter_gets_nothing_and_users_are_isolated(api):
    api.get("/api/inbox")
    as_user(api, "carol")
    assert api.get("/api/inbox").json() == {
        **api.get("/api/inbox").json(),
        "items": [],
        "unread_count": 0,
        "total": 0,
    }
    as_user(api, "ana")
    assert api.get("/api/inbox").json()["unread_count"] == 4
    ana_item = api.get("/api/inbox").json()["items"][0]["id"]
    as_user(api, "bob")
    assert api.post(f"/api/inbox/{ana_item}/read").status_code == 404  # another user's item id


def test_no_load_returns_stored_items_only(synthetic_client, synthetic_state, tmp_path, monkeypatch):
    synthetic_state.inbox_db = tmp_path / "inbox.sqlite"
    monkeypatch.setattr("app.inbox.perimeter.granted_perimeter", lambda login: ["all"])
    monkeypatch.setattr(type(synthetic_state), "has_load", lambda self: False)
    as_user(synthetic_client, "ana")
    assert synthetic_client.get("/api/inbox").json()["items"] == []


def test_engine_evaluation_runs_on_the_synthetic_load(synthetic_state):
    """The synthetic Book1 only produces REVISAR findings: the inbox (ALERTA only) is empty, and nothing crashes."""
    assert S.candidates(synthetic_state) == []


def test_mark_one_back_to_unread(api):
    items = api.get("/api/inbox").json()["items"]
    assert api.post(f"/api/inbox/{items[0]['id']}/read").json()["unread_count"] == 3
    ack = api.post(f"/api/inbox/{items[0]['id']}/unread").json()
    assert ack["unread_count"] == 4 and ack["updated"] == 1
    again = api.get("/api/inbox", params={"status": "unread"}).json()["items"]
    assert len(again) == 4 and all(i["read_at"] is None for i in again)
    assert api.post("/api/inbox/deadbeef/unread").status_code == 404


def test_unread_all_is_admin_only_and_resets_only_my_items(api):
    api.get("/api/inbox")  # listing creates the user's items
    api.post("/api/inbox/read-all")
    assert api.get("/api/inbox").json()["unread_count"] == 0
    r = api.post("/api/inbox/unread-all")  # ana is a viewer
    assert r.status_code == 403 and api.get("/api/inbox").json()["unread_count"] == 0
    as_user(api, "ana", role="admin")
    assert api.post("/api/inbox/unread-all").json() == {"unread_count": 4, "updated": 4}
    as_user(api, "bob", role="admin")  # another user's items are untouched
    api.get("/api/inbox")
    assert api.post("/api/inbox/unread-all").json()["updated"] == 0
