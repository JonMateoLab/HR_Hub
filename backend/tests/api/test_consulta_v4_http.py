"""Consulta v4 through POST /api/ask: ONE merged engine on the v3 core; v2 is never called (ADR-0041 amended).

TRACE: ADR-0041; ADR-0038 (version flag); design 20 §3 (state per turn)
"""

from __future__ import annotations

import pytest

from app.agents.consulta.v4 import pipeline
from app.consulta import runner
from tests.api.test_consulta_context import _v3_fake


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    monkeypatch.delenv("SPP_AUTH_MODE", raising=False)
    monkeypatch.setenv("SPP_USER", "alice")
    monkeypatch.setenv("SPP_ADMINS", "alice")
    monkeypatch.setattr(runner, "LOG_PATH", tmp_path / "consulta.jsonl")


def test_a_v4_conversation_runs_one_engine_and_carries_its_state(synthetic_client, monkeypatch):
    seen3: list = []
    monkeypatch.setattr(pipeline, "answer_v3", _v3_fake(seen3))

    def no_v2(*a, **k):
        raise AssertionError("v4 must never call v2")

    monkeypatch.setattr("app.agents.consulta.v2.answer_v2", no_v2)
    a = synthetic_client.post("/api/ask", json={"question": "revenue portugal"}).json()
    assert a.get("engine") == "v3", a
    for q in ("y sales", "y revenue"):
        r = synthetic_client.post(
            "/api/ask", json={"question": q, "conversation_id": a["conversation_id"]}
        ).json()
        assert r.get("engine") == "v3", r
    assert len(seen3) == 3
    # each follow-up got the state of the turn before
    assert seen3[1][0] is not None and seen3[2][0] is not None
    turns = synthetic_client.get(f"/api/conversations/{a['conversation_id']}").json()["turns"]
    assert len(turns) == 3
