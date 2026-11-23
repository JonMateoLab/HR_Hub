"""v3 plumbing: runner over answer_v3 stub (no version switch since ADR-0041). TRACE: ADR-0038, design 18 §12.1."""

from __future__ import annotations

import pytest

from app.agents.consulta.agent import AskResult
from app.agents.consulta.v4 import pipeline
from app.consulta import runner


def _not_built(q, c, h):
    raise RuntimeError("v3 no disponible")


def test_a_raising_v3_propagates_from_answer_v3(monkeypatch):
    monkeypatch.setattr(pipeline, "answer_v3", _not_built)
    with pytest.raises(RuntimeError):
        pipeline.answer_v3("hola", {}, [])


def test_runner_v3_escaped_error_is_a_generic_unavailable(monkeypatch):
    monkeypatch.setattr(pipeline, "answer_v3", _not_built)
    with pytest.raises(runner.ConsultaUnavailable, match="error interno"):
        runner.run_consulta("hola", {}, [])


def test_runner_v3_maps_meta_and_never_hides_behind_unverified_msg(monkeypatch):
    meta = {
        "plan_json": {"p": 1}, "state_json": {"s": 1}, "plan_hash": "h", "outcome": "failed", "trace_id": "t",
        "understood": "He entendido: X", "clarify_options": [{"id": "a", "label": "A"}],
    }  # fmt: skip
    monkeypatch.setattr(
        pipeline,
        "answer_v3",
        lambda q, c, h: AskResult(answer_md="Fallback honesto", verified=False, meta=meta),
    )
    r = runner.run_consulta("q", {}, [])
    assert r.answer_md == "Fallback honesto" and r.verified is False and r.engine == "v3"
    assert (r.plan_json, r.state_json, r.plan_hash, r.outcome, r.trace_id) == (
        {"p": 1},
        {"s": 1},
        "h",
        "failed",
        "t",
    )
    assert r.understood == "He entendido: X" and r.clarify_options == [{"id": "a", "label": "A"}]


def test_runner_v3_unexpected_exception_is_503_not_500(monkeypatch, caplog):
    def boom(q, c, h):
        raise ValueError("x")

    monkeypatch.setattr(pipeline, "answer_v3", boom)
    with pytest.raises(runner.ConsultaUnavailable, match="error interno") as ei:
        runner.run_consulta("q", {}, [])
    assert "ValueError" not in str(ei.value)  # A2: generic to the user ...
    assert any(
        r.exc_info and r.exc_info[0] is ValueError for r in caplog.records
    )  # ... the traceback in the log
