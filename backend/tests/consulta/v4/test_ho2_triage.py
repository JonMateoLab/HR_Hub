"""Hold-out stream 2, cause 2: a plan that fails twice leaves the WHY in its trace (the hold-out kept only codes)."""

from __future__ import annotations

from app.agents.consulta.v4.qpl.validate import QVError, triage_lines
from tests.consulta.v4.e2e_support import ask, data_access, make_engine


def test_triage_lines_keep_code_path_and_a_short_message_only():
    errs = [QVError("QV-04", "steps[0].limit", "El límite 7 no coincide con ningún recuento" + " x" * 200), QVError("QV-01", "", "JSON no válido")]
    out = triage_lines(errs)
    assert out[0].startswith("QV-04 steps[0].limit: El límite 7") and len(out[0]) < 200
    assert out[1] == "QV-01 : JSON no válido"
    assert len(triage_lines(errs * 5)) == 4


def test_a_failed_turn_trace_carries_the_messages(tools, tmp_path):
    from app.agents.consulta.v4.trace import TraceWriter, read_traces

    eng = make_engine(data_access(tools))
    eng.trace_writer = TraceWriter(tmp_path / "t.jsonl", redact=False)
    # a plan that cannot validate (a mention id the table does not have): the honest fallback, with the why in the trace
    bad = {"type": "query", "steps": [{"id": "s1", "output": "valor", "measures": [{"key": "Revenue"}], "perimeter": {"op": "mention", "id": "m9"}}]}
    r = ask(eng, "Revenue de LS", bad)
    assert r.meta["outcome"] == "failed"
    (t,) = list(read_traces(tmp_path / "t.jsonl"))
    assert "QV-04" in t.qv_errors and any(line.startswith("QV-04 ") and "m9" in line for line in t.errors), t.errors
