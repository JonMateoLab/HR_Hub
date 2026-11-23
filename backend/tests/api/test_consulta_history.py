"""Consulta history endpoints + identity. TRACE: FR-14, ADR-0009, TDS §8."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.api.main import create_app

H = "X-MS-CLIENT-PRINCIPAL-NAME"


@pytest.fixture(autouse=True)
def _local_auth(monkeypatch):
    monkeypatch.delenv("SPP_AUTH_MODE", raising=False)
    monkeypatch.setenv("SPP_USER", "alice")


def test_me_local_uses_spp_user(synthetic_client):
    assert synthetic_client.get("/api/me").json() == {
        "user": "alice",
        "source": "local",
        "role": "viewer",
        "display_name": None,
        "blocks": [],
    }


def test_me_ignores_query_body_and_header_in_local_mode(synthetic_client):
    r = synthetic_client.get("/api/me?user=mallory", headers={H: "mallory"})
    assert r.json() == {
        "user": "alice",
        "source": "local",
        "role": "viewer",
        "display_name": None,
        "blocks": [],
    }


def test_me_falls_back_to_os_login(synthetic_client, monkeypatch):
    monkeypatch.delenv("SPP_USER")
    monkeypatch.setattr("getpass.getuser", lambda: "oslogin")
    assert synthetic_client.get("/api/me").json() == {
        "user": "oslogin",
        "source": "local",
        "role": "viewer",
        "display_name": None,
        "blocks": [],
    }


def test_easy_auth_reads_header_and_401_without(synthetic_client, monkeypatch):
    monkeypatch.setenv("SPP_AUTH_MODE", "easy-auth")
    assert synthetic_client.get("/api/me").status_code == 401
    assert synthetic_client.get("/api/conversations").status_code == 401
    assert synthetic_client.post("/api/ask", json={"question": "hola"}).status_code == 401
    r = synthetic_client.get("/api/me", headers={H: "bob@acme.com"})
    assert r.json() == {
        "user": "bob@acme.com",
        "source": "easy-auth",
        "role": "viewer",
        "display_name": None,
        "blocks": [],
    }


def test_ask_503_persists_turn_and_returns_ids(synthetic_client):
    r = synthetic_client.post("/api/ask", json={"question": "¿Cómo va LS?", "context": {"lens": "ls"}})
    assert r.status_code == 503
    body = r.json()
    assert body["detail"] == "Consulta no disponible: CLI no disponible en tests"
    cid, tid = body["conversation_id"], body["turn_id"]
    lst = synthetic_client.get("/api/conversations").json()
    assert len(lst) == 1 and lst[0]["id"] == cid and lst[0]["turns"] == 1
    assert lst[0]["title"] == "¿Cómo va LS?" and lst[0]["load_id"]
    d = synthetic_client.get(f"/api/conversations/{cid}").json()
    assert d["context"] == {"lens": "ls"}
    (t,) = d["turns"]
    assert t["id"] == tid and t["seq"] == 1 and t["question"] == "¿Cómo va LS?"
    assert t["answer_md"] is None and t["error"] == "Consulta no disponible: CLI no disponible en tests"
    assert t["charts"] == [] and t["tool_calls"] == [] and t["verified"] is False


def test_continue_conversation_appends_seq(synthetic_client):
    cid = synthetic_client.post("/api/ask", json={"question": "uno"}).json()["conversation_id"]
    r = synthetic_client.post("/api/ask", json={"question": "dos", "conversation_id": cid})
    assert r.json()["conversation_id"] == cid
    d = synthetic_client.get(f"/api/conversations/{cid}").json()
    assert [t["seq"] for t in d["turns"]] == [1, 2] and d["title"] == "uno"
    assert len(synthetic_client.get("/api/conversations").json()) == 1


def test_long_title_truncated(synthetic_client):
    synthetic_client.post("/api/ask", json={"question": "y" * 300})
    assert len(synthetic_client.get("/api/conversations").json()[0]["title"]) == 80


def test_ask_success_path_fills_turn(synthetic_client, monkeypatch):
    from app.consulta import runner

    monkeypatch.setattr(
        runner,
        "run_consulta",
        lambda q, ctx, hist: runner.ConsultaResult(
            "**LS** va bien", [{"id": "c1"}], [{"tool": "get_kpis"}], True
        ),
    )
    r = synthetic_client.post("/api/ask", json={"question": "hola"})
    assert r.status_code == 200
    b = r.json()
    assert set(b) == {
        "conversation_id",
        "turn_id",
        "answer_md",
        "charts",
        "tool_calls",
        "verified",
        "components",
    }
    t = synthetic_client.get(f"/api/conversations/{b['conversation_id']}").json()["turns"][0]
    assert t["answer_md"] == "**LS** va bien" and t["verified"] is True and t["error"] is None


def test_isolation_over_http(synthetic_client, monkeypatch):
    cid = synthetic_client.post("/api/ask", json={"question": "secreto"}).json()["conversation_id"]
    monkeypatch.setenv("SPP_USER", "bob")
    assert synthetic_client.get("/api/conversations").json() == []
    assert synthetic_client.get(f"/api/conversations/{cid}").status_code == 404
    assert synthetic_client.patch(f"/api/conversations/{cid}", json={"title": "x"}).status_code == 404
    assert synthetic_client.delete(f"/api/conversations/{cid}").status_code == 404
    assert (
        synthetic_client.post("/api/ask", json={"question": "x", "conversation_id": cid}).status_code == 404
    )
    monkeypatch.setenv("SPP_USER", "alice")
    d = synthetic_client.get(f"/api/conversations/{cid}").json()
    assert d["title"] == "secreto" and len(d["turns"]) == 1


def test_rename_and_delete(synthetic_client):
    cid = synthetic_client.post("/api/ask", json={"question": "uno"}).json()["conversation_id"]
    r = synthetic_client.patch(f"/api/conversations/{cid}", json={"title": "  Nuevo  "})
    assert r.status_code == 200 and r.json()["title"] == "Nuevo" and r.json()["turns"] == 1
    assert synthetic_client.patch(f"/api/conversations/{cid}", json={"title": "  "}).status_code == 422
    assert synthetic_client.delete(f"/api/conversations/{cid}").status_code == 204
    assert synthetic_client.get(f"/api/conversations/{cid}").status_code == 404
    assert synthetic_client.get("/api/conversations").json() == []


def test_trash_restore_purge_over_http(synthetic_client, monkeypatch):
    cid = synthetic_client.post("/api/ask", json={"question": "para la papelera"}).json()["conversation_id"]
    # purge of a live conversation is refused (nothing lost)
    assert synthetic_client.delete(f"/api/conversations/{cid}?purge=true").status_code == 404
    assert synthetic_client.get(f"/api/conversations/{cid}").status_code == 200
    assert synthetic_client.delete(f"/api/conversations/{cid}").status_code == 204
    trash = synthetic_client.get("/api/conversations/trash").json()
    assert [t["id"] for t in trash] == [cid] and trash[0]["deleted_at"]
    # another user neither sees nor restores nor purges it
    monkeypatch.setenv("SPP_USER", "bob")
    assert synthetic_client.get("/api/conversations/trash").json() == []
    assert synthetic_client.post(f"/api/conversations/{cid}/restore").status_code == 404
    assert synthetic_client.delete(f"/api/conversations/{cid}?purge=true").status_code == 404
    monkeypatch.setenv("SPP_USER", "alice")
    r = synthetic_client.post(f"/api/conversations/{cid}/restore")
    assert r.status_code == 200 and r.json()["id"] == cid and r.json()["deleted_at"] is None
    assert synthetic_client.get(f"/api/conversations/{cid}").json()["turns"]
    assert synthetic_client.get("/api/conversations/trash").json() == []
    assert synthetic_client.post(f"/api/conversations/{cid}/restore").status_code == 404  # not trashed
    synthetic_client.delete(f"/api/conversations/{cid}")
    assert synthetic_client.delete(f"/api/conversations/{cid}?purge=true").status_code == 204
    assert synthetic_client.get("/api/conversations/trash").json() == []
    assert synthetic_client.post(f"/api/conversations/{cid}/restore").status_code == 404


def test_ask_validation(synthetic_client):
    assert synthetic_client.post("/api/ask", json={"question": "   "}).status_code == 422
    assert synthetic_client.post("/api/ask", json={}).status_code == 422


def test_history_survives_app_restart(synthetic_state, monkeypatch):
    with TestClient(create_app(synthetic_state, autoload=False)) as c1:
        cid = c1.post("/api/ask", json={"question": "persistente"}).json()["conversation_id"]
    synthetic_state._conversations = None  # new process: store re-opened from disk
    with TestClient(create_app(synthetic_state, autoload=False)) as c2:
        assert c2.get(f"/api/conversations/{cid}").json()["title"] == "persistente"


def test_cors_allows_patch_delete(synthetic_client):
    r = synthetic_client.options(
        "/api/conversations/x",
        headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "DELETE"},
    )
    assert r.status_code == 200 and "DELETE" in r.headers["access-control-allow-methods"]


def test_ask_maps_agent_result_with_components(synthetic_client, monkeypatch):
    """Wiring: runner -> answer_v3 (v4); components persisted (nullable column) next to charts."""
    from app.agents.consulta.agent import AskResult
    from app.agents.consulta.v4 import pipeline

    chart = {"id": "ch_1", "type": "chart"}
    table = {"id": "tb_1", "type": "table"}
    ok = AskResult(
        "Revenue **68.491,32 k$**", [chart], [chart, table], [{"tool": "get_kpis", "args": {}}], True
    )
    monkeypatch.setattr(pipeline, "answer_v3", lambda q, ctx=None, hist=None: ok)
    b = synthetic_client.post("/api/ask", json={"question": "revenue"}).json()
    assert b["verified"] is True and b["charts"] == [chart] and b["components"] == [chart, table]
    t = synthetic_client.get(f"/api/conversations/{b['conversation_id']}").json()["turns"][0]
    assert t["components"] == [chart, table] and t["charts"] == [chart]
