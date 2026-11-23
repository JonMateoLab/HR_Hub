"""ISSUE-065: POST /api/ask hands the engine the blocks of the REQUEST's user (user store, ADR-0036), never the client's."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4 import pipeline
from app.consulta import runner
from app.users import get_store
from tests.api.test_consulta_context import _v3_fake


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    monkeypatch.delenv("SPP_AUTH_MODE", raising=False)
    monkeypatch.setenv("SPP_USER", "alice")
    monkeypatch.setenv("SPP_ADMINS", "alice")
    monkeypatch.setattr(runner, "LOG_PATH", tmp_path / "consulta.jsonl")


def _spy(monkeypatch):
    ctxs: list[dict] = []
    fake = _v3_fake([])

    def spy(q, ctx, hist):
        ctxs.append(dict(ctx))
        return fake(q, ctx, hist)

    monkeypatch.setattr(pipeline, "answer_v3", spy)
    return ctxs


def test_the_engine_gets_the_blocks_of_the_user_store(synthetic_client, monkeypatch):
    get_store().create("alice", "Alice", "alice@accenture.com", "admin", ["NS", "JC"], [], actor="test")
    ctxs = _spy(monkeypatch)
    r = synthetic_client.post("/api/ask", json={"question": "mis clientes", "context": {"_user_blocks": ["MO"]}})
    assert r.status_code == 200, r.text
    assert ctxs[0]["_user_blocks"] == ["NS", "JC"]  # in selector order; what the client sent is ignored


def test_a_user_with_no_block_gets_an_empty_list(synthetic_client, monkeypatch):
    ctxs = _spy(monkeypatch)
    assert synthetic_client.post("/api/ask", json={"question": "mis clientes"}).status_code == 200
    assert ctxs[0]["_user_blocks"] == []
