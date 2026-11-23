"""Per-question trace (design 18 §11.1): shape, privacy, writer, v2 adapter."""

from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from app.agents.consulta.v4.trace import (
    Trace,
    TraceBuilder,
    TraceWriter,
    hash_obj,
    hash_text,
    read_traces,
    trace_from_v2_meta,
)

# the example of design 18 §11.1, verbatim in structure
DESIGN_EXAMPLE = {
    "trace_id": "abc", "ts": "2026-10-29T10:00:00+00:00", "engine": "v3",
    "versions": {"qpl": "3.0", "catalog": "c1", "lexicon": "l1", "translator": "t1", "templates": "x1", "engine": "e1"},
    "user_hash": "u", "conversation_id": "cv", "turn_seq": 3, "load_id": "ld",
    "question_hash": "q", "delex_hash": "d", "state_digest": "s",
    "path": "llm",
    "llm_calls": [{"role": "translate", "model": "haiku", "ms": 1200, "in_tok": 900, "out_tok": 120, "cost_usd": 0.004, "ok": True}],
    "mentions": {"n": 5, "near": 1, "unknown": 0, "ambiguous": 1},
    "plan_hash": "p", "plan_outputs": ["ranking"], "qv_errors": ["QV-05"],
    "steps": [{"id": "s1", "requests": 3, "rows": 12, "ms": 140, "request_hashes": ["h1"]}],
    "verdict": {"outcome": "verified_with_assumption", "checks": {"VC-01": "pass", "VC-11": "annotated"}, "retry": False, "bug": False},
    "answer_hash": "a",
    "t": {"resolve": 1, "cache": 0, "llm": 1200, "repair": 0, "exec": 140, "answer": 5, "verify": 8, "wording": 0, "total": 1400},
}  # fmt: skip


def test_design_example_validates_and_roundtrips():
    t = Trace.model_validate(DESIGN_EXAMPLE)
    assert t.cost_usd == 0.004 and t.n_llm_calls == 1 and t.total_ms == 1400
    assert Trace.model_validate_json(t.to_line()).to_dict() == t.to_dict()


def test_unknown_fields_are_rejected():
    with pytest.raises(ValidationError):
        Trace.model_validate({**DESIGN_EXAMPLE, "surprise": 1})


def test_partial_trace_is_valid_for_any_engine():
    t = Trace(engine="v2")
    assert t.llm_calls == [] and t.verdict.outcome is None and t.t == {}


def test_cache_hit_by_path_or_level():
    assert Trace(path="cache_t1").cache_hit()
    assert Trace(path="llm", cache={"t0": "miss", "answer": "hit"}).cache_hit()
    assert not Trace(path="llm", cache={"t0": "miss", "t1": "miss"}).cache_hit()


def test_cost_sums_calls_ignoring_unknown():
    tb = TraceBuilder()
    tb.llm_call("translate", "haiku", 10, cost_usd=0.01)
    tb.llm_call("repair", "haiku", 10)
    tb.llm_call("wording", "sonnet", 10, cost_usd=0.02)
    assert tb.build().cost_usd == pytest.approx(0.03)
    assert Trace().cost_usd == 0


def test_builder_accumulates_stage_time_and_total():
    tb = TraceBuilder()
    with tb.stage("exec"):
        pass
    with tb.stage("exec"):
        pass
    with tb.stage("verify"):
        pass
    t = tb.build()
    assert set(t.t) == {"exec", "verify", "total"}
    assert t.t["total"] >= t.t["exec"] >= 0


def test_builder_stage_closes_on_exception():
    tb = TraceBuilder()
    with pytest.raises(RuntimeError), tb.stage("llm"):
        raise RuntimeError("boom")
    assert "llm" in tb.build().t


def test_answer_hash_covers_components_and_is_stable():
    def h(md, comps):
        tb = TraceBuilder()
        tb.set_answer(md, comps)
        return tb.build().answer_hash

    assert h("a", [{"x": 1}]) == h("a", [{"x": 1}])
    assert h("a", [{"x": 1}]) != h("a", [{"x": 2}])
    assert h("a", None) != h("b", None)


def test_redaction_drops_all_text_and_keeps_hashes():
    tb = TraceBuilder()
    tb.set_question("¿CCI de Iberdrola?", keep_text=True)
    tb.set_answer("El CCI es 12,3 k$", keep_text=True)
    tb.trace.plan = {"client": "Iberdrola"}
    t = tb.build()
    local, azure = t.to_line(), t.to_line(redact=True)
    assert "Iberdrola" in local and "12,3" in local
    assert "Iberdrola" not in azure and "12,3" not in azure
    d = json.loads(azure)
    assert d["question_hash"] == hash_text("¿CCI de Iberdrola?") and d["answer_hash"]
    assert not {"plan", "question_text", "answer_text"} & set(d)


def test_hash_helpers():
    assert hash_text(None) is None and len(hash_text("x")) == 16
    assert hash_obj({"a": 1, "b": 2}) == hash_obj({"b": 2, "a": 1})
    assert hash_obj({"a": 1}) != hash_obj({"a": 2})


def test_writer_appends_lines_and_reader_roundtrips(tmp_path):
    w = TraceWriter(tmp_path / "logs" / "t.jsonl")
    for i in range(3):
        w.write(Trace(turn_seq=i))
    assert [t.turn_seq for t in read_traces(w.path)] == [0, 1, 2]


def test_reader_skips_corrupt_and_blank_lines(tmp_path):
    p = tmp_path / "t.jsonl"
    p.write_text(Trace(turn_seq=1).to_line() + "\n\n{not json\n" + Trace(turn_seq=2).to_line() + "\n")
    assert [t.turn_seq for t in read_traces(p)] == [1, 2]
    assert list(read_traces(tmp_path / "missing.jsonl")) == []


def test_writer_redact_mode(tmp_path):
    w = TraceWriter(tmp_path / "t.jsonl", redact=True)
    w.write(Trace(question_text="secreto", plan={"a": 1}))
    assert "secreto" not in w.path.read_text()


def test_writer_never_raises_on_unwritable_path(tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    TraceWriter(blocker / "sub" / "t.jsonl").write(Trace())  # parent is a file: OSError swallowed


def test_v2_adapter_maps_meta():
    meta = {
        "llm_calls": 3, "llm_by_stage": {"planner": 2, "writer": 1}, "llm_ms": {"planner": 4000, "writer": 900},
        "stage_ms": {"planner": 4000, "requester": 300, "verifier": 20}, "cost_usd": 0.05, "latency_s": 5.5,
        "plan": {"intent": "ranking", "metric": "Revenue"},
    }  # fmt: skip
    t = trace_from_v2_meta(meta, "pregunta", "resp", verified=True, model="haiku")
    assert t.engine == "v2" and t.path == "llm" and t.n_llm_calls == 3
    assert t.cost_usd == pytest.approx(0.05)
    assert [c.model for c in t.llm_calls] == ["haiku", "haiku", None]
    assert t.t["total"] == 5500.0 and t.t["requester"] == 300.0
    assert t.verdict.outcome == "verified" and t.plan_hash == hash_obj(meta["plan"])
    assert t.plan is None  # text/plan only with keep_text


def test_v2_adapter_equal_plans_equal_hash_and_outcomes():
    a = trace_from_v2_meta({"plan": {"a": 1, "b": 2}}, "q", verified=False)
    b = trace_from_v2_meta({"plan": {"b": 2, "a": 1}}, "q", verified=False)
    assert a.plan_hash == b.plan_hash and a.verdict.outcome == "failed"
    assert trace_from_v2_meta({"non_answer": True}, "q", verified=False).verdict.outcome == "clarify"
    assert trace_from_v2_meta({}, "q").verdict.outcome is None
    assert trace_from_v2_meta({}, "q").path == "recognizer"  # no planner call: answered without the LLM
