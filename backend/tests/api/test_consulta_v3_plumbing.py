"""/api/ask v3 plumbing over HTTP: optional v3 fields, feedback; no engine override (ADR-0041).
TRACE: ADR-0038, design 18 §11.3, §12.1-12.3."""

from __future__ import annotations

import pytest

from app.agents.consulta.agent import AskResult
from app.agents.consulta.v4 import pipeline
from app.consulta import runner


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    monkeypatch.delenv("SPP_AUTH_MODE", raising=False)
    monkeypatch.setenv("SPP_USER", "alice")
    monkeypatch.setenv("SPP_ADMINS", "alice")
    stub = lambda q, ctx=None, hist=None: AskResult(answer_md="respuesta v2", verified=True)  # noqa: E731
    monkeypatch.setattr(runner, "answer", stub)  # v1
    monkeypatch.setattr("app.agents.consulta.v2.answer_v2", stub)


V2_BODY = {"answer_md": "respuesta v2", "charts": [], "tool_calls": [], "verified": True, "components": []}


def _v3_ok(q, ctx, hist):
    return AskResult(
        answer_md="v3 responde", verified=True,
        meta={"plan_json": {"o": 1}, "state_json": {"focus": "LS"}, "plan_hash": "ph", "outcome": "verified",
              "trace_id": "tr-1", "understood": "He entendido: LS", "assumptions": ["Sep"],
              "clarify_options": [{"id": "a", "label": "Opción A"}]},
    )  # fmt: skip


def _strip_ids(b):
    return {k: v for k, v in b.items() if k not in ("conversation_id", "turn_id")}


def test_v4_returns_optional_fields_and_stores_them(synthetic_client, monkeypatch):
    monkeypatch.setattr(pipeline, "answer_v3", _v3_ok)
    r = synthetic_client.post("/api/ask", json={"question": "hola"})
    b = r.json()
    assert r.status_code == 200
    assert b["engine"] == "v3" and b["plan_hash"] == "ph" and b["trace_id"] == "tr-1"
    assert (
        b["understood"] == "He entendido: LS" and b["outcome"] == "verified" and b["assumptions"] == ["Sep"]
    )
    assert b["clarify_options"] == [{"id": "a", "label": "Opción A"}]
    t = synthetic_client.get(f"/api/conversations/{b['conversation_id']}").json()["turns"][0]
    assert t["answer_md"] == "v3 responde"


def test_state_threads_across_v3_turns_and_client_cannot_inject_it(synthetic_client, monkeypatch):
    seen = []

    def fake(q, ctx, hist):
        seen.append(ctx.get(pipeline.STATE_CONTEXT_KEY))
        return _v3_ok(q, ctx, hist)

    monkeypatch.setattr(pipeline, "answer_v3", fake)
    cid = synthetic_client.post(
        "/api/ask", json={"question": "uno", "context": {"_v3_state": {"evil": 1}}}
    ).json()["conversation_id"]
    synthetic_client.post("/api/ask", json={"question": "dos", "conversation_id": cid})
    assert seen == [None, {"focus": "LS"}]


def test_v3_engine_escape_is_a_generic_503(synthetic_client, monkeypatch):
    def not_built(q, c, h):
        raise RuntimeError("v3 no disponible")

    monkeypatch.setattr(pipeline, "answer_v3", not_built)
    r = synthetic_client.post("/api/ask", json={"question": "hola"})
    assert (
        r.status_code == 503
        and "error interno" in r.json()["detail"]
        and "v3 no disponible" not in r.json()["detail"]
    )
    assert {"conversation_id", "turn_id"} <= set(r.json())


# ------------------------------------------------------------ feedback (§11.3)
def _turn(client, monkeypatch):
    monkeypatch.setattr(pipeline, "answer_v3", _v3_ok)
    b = client.post("/api/ask", json={"question": "hola"}).json()
    return b["conversation_id"], b["turn_id"]


def test_feedback_down_with_reason_links_trace(synthetic_client, monkeypatch):
    cid, tid = _turn(synthetic_client, monkeypatch)
    r = synthetic_client.post(
        f"/api/conversations/{cid}/turns/{tid}/feedback",
        json={"rating": "down", "reason": "cifra_erronea", "comment": " no cuadra "},
    )
    assert r.status_code == 200
    b = r.json()
    assert (b["turn_id"], b["rating"], b["reason"], b["comment"], b["trace_id"]) == (
        tid, "down", "cifra_erronea", "no cuadra", "tr-1",
    )  # fmt: skip


def test_feedback_validation_and_isolation(synthetic_client, monkeypatch):
    cid, tid = _turn(synthetic_client, monkeypatch)
    url = f"/api/conversations/{cid}/turns/{tid}/feedback"
    assert synthetic_client.post(url, json={"rating": "up", "reason": "lenta"}).status_code == 422
    assert synthetic_client.post(url, json={"rating": "down", "reason": "inventado"}).status_code == 422
    assert synthetic_client.post(url, json={"rating": "meh"}).status_code == 422
    assert synthetic_client.post(url, json={"rating": "up"}).status_code == 200
    assert (
        synthetic_client.post(
            f"/api/conversations/{cid}/turns/nope/feedback", json={"rating": "up"}
        ).status_code
        == 404
    )
    monkeypatch.setenv("SPP_USER", "bob")
    assert synthetic_client.post(url, json={"rating": "up"}).status_code == 404  # someone else's turn


def test_choice_reaches_the_engine_as_context_choice_and_is_never_stored(synthetic_client, monkeypatch):
    """A clicked clarification option (design 18 §12.3): `AskRequest.choice` -> `context["choice"]`, per request only."""
    seen = []

    def fake(q, ctx, hist):
        seen.append(ctx.get("choice"))
        return _v3_ok(q, ctx, hist)

    monkeypatch.setattr(pipeline, "answer_v3", fake)
    cid = synthetic_client.post("/api/ask", json={"question": "uno"}).json()["conversation_id"]
    synthetic_client.post("/api/ask", json={"question": "Opción A", "conversation_id": cid, "choice": "a"})
    synthetic_client.post("/api/ask", json={"question": "tres", "conversation_id": cid})
    assert seen == [None, "a", None]
    assert "choice" not in synthetic_client.get(f"/api/conversations/{cid}").json()["context"]


def test_a_reloaded_conversation_carries_understood_assumptions_and_options(synthetic_client, monkeypatch):
    monkeypatch.setattr(pipeline, "answer_v3", _v3_ok)
    cid = synthetic_client.post("/api/ask", json={"question": "hola"}).json()["conversation_id"]
    t = synthetic_client.get(f"/api/conversations/{cid}").json()["turns"][0]
    assert (
        t["understood"] == "He entendido: LS" and t["assumptions"] == ["Sep"] and t["outcome"] == "verified"
    )
    assert t["clarify_options"] == [{"id": "a", "label": "Opción A"}] and t["trace_id"] == "tr-1"


def _old_v2_conversation(synthetic_client):
    """A conversation stored by the retired v2 engine: a turn with engine 'v2' and no plan / state."""
    store = synthetic_client.app.state.spp.conversations
    conv = store.create("alice", "q", None, None)
    t = store.append_turn(conv.id, "alice", "revenue portugal")
    store.fill_turn(t.id, "alice", "respuesta v2", [], [{"tool": "v2.planner"}], True, [], engine="v2")
    return conv.id


def test_an_old_v2_turn_reloads_without_v3_values(synthetic_client):
    cid = _old_v2_conversation(synthetic_client)
    t = synthetic_client.get(f"/api/conversations/{cid}").json()["turns"][0]
    assert t["answer_md"] == "respuesta v2" and t["engine"] is None
    assert t["understood"] is None and t["clarify_options"] is None and t["outcome"] is None


def test_a_follow_up_to_an_old_v2_turn_continues_on_v4_from_a_fresh_state(synthetic_client, monkeypatch):
    seen = []

    def fake(q, ctx, hist):
        seen.append(ctx.get(pipeline.STATE_CONTEXT_KEY))
        return _v3_ok(q, ctx, hist)

    monkeypatch.setattr(pipeline, "answer_v3", fake)
    cid = _old_v2_conversation(synthetic_client)
    b = synthetic_client.post("/api/ask", json={"question": "y sales", "conversation_id": cid})
    assert b.status_code == 200 and b.json()["engine"] == "v3"
    assert seen == [None]  # no v3 state stored by the v2 turn: starts fresh, no engine-change note
    assert "note" not in (b.json().get("context_used") or {})


# ---- H3 security: rate limit (M3), context whitelist and identity (L2 / R6), closed 503 reason (M2)
def test_ask_is_rate_limited_per_user_with_a_clear_429(synthetic_client, monkeypatch):
    from app.api import ratelimit

    monkeypatch.setattr(pipeline, "answer_v3", _v3_ok)
    monkeypatch.setattr(ratelimit.ask_limiter, "per_min", 2)
    ratelimit.ask_limiter._b.clear()
    assert [synthetic_client.post("/api/ask", json={"question": "hola"}).status_code for _ in range(2)] == [
        200,
        200,
    ]
    r = synthetic_client.post("/api/ask", json={"question": "hola"})
    assert r.status_code == 429 and "límite de consultas por minuto" in r.json()["detail"]
    assert int(r.headers["Retry-After"]) >= 1


def test_context_is_whitelisted_choice_and_identity_come_only_from_the_server(synthetic_client, monkeypatch):
    seen = []

    def fake(q, ctx, hist):
        seen.append(dict(ctx))
        return _v3_ok(q, ctx, hist)

    monkeypatch.setattr(pipeline, "answer_v3", fake)
    evil = {"lens": "cg-lead", "choice": "evil", "conversation_id": "someone-elses", "note": "x" * 100}
    r = synthetic_client.post("/api/ask", json={"question": "uno", "context": evil})
    cid = r.json()["conversation_id"]
    ctx = seen[0]
    assert ctx.get("choice") is None and ctx["lens"] == "cg-lead" and "note" not in ctx
    assert ctx["conversation_id"] == cid and ctx["_user"] == "alice"
    stored = synthetic_client.get(f"/api/conversations/{cid}").json()["context"]
    assert stored == {"lens": "cg-lead"}  # nothing else persisted
    synthetic_client.post("/api/ask", json={"question": "dos", "conversation_id": cid, "choice": "opt1"})
    assert seen[1]["choice"] == "opt1"


def test_oversized_context_is_422(synthetic_client):
    r = synthetic_client.post("/api/ask", json={"question": "hola", "context": {"lens": "x" * 3000}})
    assert r.status_code == 422


def test_503_carries_only_the_closed_reason(synthetic_client, monkeypatch):
    from app.agents.consulta.v2.llm import LlmUnavailable

    def boom(q, c, h):
        raise LlmUnavailable("secret /home/x stderr", detail="secret /home/x stderr")

    monkeypatch.setattr(pipeline, "answer_v3", boom)
    r = synthetic_client.post("/api/ask", json={"question": "hola"})
    assert r.status_code == 503 and "secret" not in r.text


def test_engine_field_in_the_body_is_rejected_and_the_answer_comes_from_v4(synthetic_client, monkeypatch):
    """ADR-0041: no per-request engine override (strict body: 422). Without it, v4 (v3 core) answers."""
    monkeypatch.setattr(pipeline, "answer_v3", _v3_ok)
    for eng in ("v1", "v2", "v3", "shadow", "v4"):
        r = synthetic_client.post("/api/ask", json={"question": "hola", "engine": eng})
        assert r.status_code == 422, eng
    b = synthetic_client.post("/api/ask", json={"question": "hola"}).json()
    assert b["engine"] == "v3" and b["answer_md"] == "v3 responde"
