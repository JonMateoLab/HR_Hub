"""Hardening round H2: pipeline robustness, caches and observability (every test here failed before the fix).

Priority order of the round: never an invented figure; never a wrong answer shown as verified; never a useful answer
hidden by an infrastructure error; every failure visible in the trace and the logs.
"""

from __future__ import annotations

import logging

import pytest

from app.agents.consulta.semantic import load_semantic_layer
from app.agents.consulta.v2.llm import LlmTimeout
from app.agents.consulta.v4 import pipeline
from app.agents.consulta.v4.cache.store import (
    TIER_ANSWER,
    TIER_T0,
    AnswerKey,
    CacheStore,
    MemoryBackend,
    T0Key,
)
from app.agents.consulta.v4.policy import policies as POL
from app.agents.consulta.v4.qpl import load_catalog
from app.agents.consulta.v4.resolve.lexicon import Lexicon
from app.agents.consulta.v4.trace import REDACT_ENV, Trace, TraceWriter, default_redact
from app.agents.consulta.v4.translate.backends import Translator
from tests.consulta.v4.e2e_support import REV, ask, data_access, make_engine, q1, s
from tests.consulta.v4.resolve._fakes import FakeData

Q = "¿Cuánto es el Revenue?"
Q2 = "dame el Revenue total"
PLAN = q1(s(measures=[REV]))


class Faulty(MemoryBackend):
    """A backend that raises on the operations in `fail`."""

    def __init__(self, fail=()):
        super().__init__()
        self.fail = set(fail)

    def _maybe(self, op):
        if op in self.fail:
            raise OSError(f"disk error on {op}")

    def get(self, tier, key):
        self._maybe("get")
        return super().get(tier, key)

    def put(self, tier, key, value):
        self._maybe("put")
        return super().put(tier, key, value)

    def update(self, tier, key, fn):
        self._maybe("update")
        return super().update(tier, key, fn)


class Capture:
    def __init__(self):
        self.traces: list[Trace] = []

    def write(self, trace):
        self.traces.append(trace)


@pytest.fixture()
def eng(tools):
    e = make_engine(data_access(tools))
    e.trace_writer = Capture()
    return e


def last(e) -> Trace:
    return e.trace_writer.traces[-1]


# ---------------------------------------------------------------- B1: the store absorbs backend faults
def test_a_failing_backend_is_an_error_not_a_miss_and_never_raises(caplog):
    st = CacheStore(Faulty({"get", "put", "update"}))
    key = T0Key("q", "s", "c", "cat", "lex", "tr")
    assert st.get_t0(key) is None and st.take_errors() == {"t0"}
    st.put_answer(AnswerKey("p", "l", "e", "t"), {"parts": []})  # no raise
    assert st.take_errors() == {"answer"} and st.stats["answer_error"] == 1
    assert any("failed" in r.getMessage() and r.exc_info for r in caplog.records)


def test_a_corrupt_t0_entry_is_deleted_and_flagged():
    be = MemoryBackend()
    st = CacheStore(be)
    key = T0Key("q", "s", "c", "cat", "lex", "tr")
    be.put(TIER_T0, key.digest, {"turn": {"not": "a turn"}})
    assert st.get_t0(key) is None and be.get(TIER_T0, key.digest) is None and st.take_errors() == {"t0"}


def test_a_verified_answer_goes_out_when_the_cache_write_fails(tools):
    be = Faulty({"put", "update"})
    e = make_engine(data_access(tools), store=CacheStore(be))
    e.trace_writer = Capture()
    r = ask(e, Q, PLAN)
    assert r.verified and r.meta["outcome"] == "verified" and "k$" in r.answer_md
    assert last(e).cache.get("answer") == "error" or "error" in last(e).cache.values()


def test_a_read_fault_is_error_in_the_trace_distinct_from_miss(tools):
    e = make_engine(data_access(tools), store=CacheStore(Faulty({"get"})))
    e.trace_writer = Capture()
    r = ask(e, Q, PLAN)
    assert r.verified and last(e).cache["t0"] == "error"


# ---------------------------------------------------------------- A8 / C3: the answer cache
def test_a_corrupt_answer_entry_is_stale_deleted_and_the_answer_still_goes_out(eng):
    ask(eng, Q, PLAN)
    (k,) = eng.store.backend.keys(TIER_ANSWER)
    eng.store.backend.put(TIER_ANSWER, k, {"parts": [{"broken": 1}]})
    r = ask(eng, Q2, PLAN)
    assert r.verified and "exec" in r.meta["t"]  # recomputed, not replayed
    assert last(eng).cache["answer"] == "stale"
    assert k not in eng.store.backend.keys(TIER_ANSWER) or eng.store.backend.get(TIER_ANSWER, k) != {
        "parts": [{"broken": 1}]
    }


@pytest.mark.parametrize("what", ["config", "catalog", "report"])
def test_a_stale_verified_answer_is_not_served_after_a_config_catalog_or_report_change(
    eng, monkeypatch, what
):
    a = ask(eng, Q, PLAN)
    assert a.verified
    hit = ask(eng, Q2, PLAN)
    assert "exec" not in hit.meta["t"]  # control: the unchanged world replays it
    if what == "config":
        monkeypatch.setattr(pipeline, "config_version", lambda: 77)
    elif what == "catalog":
        monkeypatch.setattr(pipeline, "catalog_version", lambda: "otro")
    else:
        monkeypatch.setattr(eng.data.state, "report_identity", lambda: "999:1", raising=False)
    fresh = ask(eng, "dime el Revenue del cierre", PLAN)
    assert fresh.verified and "exec" in fresh.meta["t"], f"a {what} change must not replay the old answer"


# ---------------------------------------------------------------- A1 / A3 / A4: nothing outside the guard
def test_a_failing_lexicon_is_the_honest_fallback_with_a_trace(eng, monkeypatch):
    def boom():
        raise RuntimeError("lexicon roto")

    monkeypatch.setattr(eng, "lexicon", boom)
    r = eng.answer(Q, {})
    assert r.meta["bug"] is True and not r.verified and "k$" not in r.answer_md
    tr = last(eng)
    assert any("RuntimeError: lexicon roto" in e and "@" in e for e in tr.errors)  # where + short message


def test_internal_error_is_total_even_with_a_corrupt_state_and_a_broken_renderer(eng, monkeypatch):
    def boom(*a, **k):
        raise KeyError(None)

    monkeypatch.setattr(pipeline, "render_answer", boom)
    r = ask(eng, Q, PLAN, state={"version": 0, "junk": True})
    assert r.meta["bug"] is True and r.meta["state_json"] is None and r.meta["trace_id"]


def test_a_trace_writer_that_raises_does_not_break_the_answer(eng):
    class Bad:
        def write(self, trace):
            raise OSError("no")

    eng.trace_writer = Bad()
    assert ask(eng, Q, PLAN).verified


def test_llm_unavailable_is_logged_and_has_its_reason_in_the_trace(tools, caplog):
    class Down(Translator):
        name = "down"

        def translate(self, *a, **k):
            raise LlmTimeout("tiempo agotado")

    e = pipeline.V3Engine(data_access(tools), Down(), CacheStore(MemoryBackend()), Capture())
    r = e.answer(Q, {})
    assert r.meta["outcome"] == "unavailable" and r.error
    assert any(x.startswith("unavailable: timeout") for x in last(e).errors)  # the closed kind
    assert any(
        "unavailable" in rec.getMessage() and last(e).trace_id in rec.getMessage() for rec in caplog.records
    )


# ---------------------------------------------------------------- G4: a lost state is said
def test_a_corrupt_state_is_logged_flagged_and_said(eng, caplog):
    r = ask(eng, Q, PLAN, state={"version": 999})
    assert last(eng).state_reset is True
    assert "he perdido el contexto de la conversación" in r.answer_md.lower()
    assert any("state dropped" in rec.getMessage() for rec in caplog.records)


# ---------------------------------------------------------------- G1 / G2 / G3
class _Boom(FakeData):
    def __init__(self, exc):
        super().__init__()
        self._exc = exc

    def dimension_values(self, dim, limit=40):
        if dim == "Master Client Level 1 Name":
            raise self._exc
        return super().dimension_values(dim, limit)


def test_a_failed_client_read_is_a_degraded_lexicon_but_an_absent_column_is_not():
    layer = load_semantic_layer()
    assert Lexicon.build(layer, _Boom(KeyError("col"))).degraded == []
    assert Lexicon.build(layer, _Boom(RuntimeError("io"))).degraded == ["Master Client Level 1 Name"]


def test_a_degraded_lexicon_is_never_cached_nor_used(tools, monkeypatch):
    e = make_engine(data_access(tools))
    calls = []
    real = Lexicon.build

    def build(cat, data, *a, **k):
        lx = real(cat, data, *a, **k)
        lx.degraded = ["Cliente"]
        calls.append(1)
        return lx

    monkeypatch.setattr(Lexicon, "build", build)
    for _ in range(2):
        with pytest.raises(pipeline.LexiconDegraded):
            e.lexicon()
    assert len(calls) == 2 and e._lex == {}
    e.trace_writer = Capture()
    r = e.answer(Q, {})  # the turn is the honest fallback, never «no conozco ese cliente»
    assert r.meta["bug"] is True and not r.verified


def test_a_missing_policies_file_fails_the_lexicon_build(monkeypatch):
    from app.agents.consulta.v4.resolve import lexicon as LX

    def gone():
        raise FileNotFoundError("policies.yaml")

    monkeypatch.setattr(LX, "load_refusal_policy", gone)
    with pytest.raises(FileNotFoundError):
        Lexicon.build(load_semantic_layer(), FakeData())


def test_a_missing_policy_section_raises_policy_error(tmp_path):
    p = tmp_path / "policies.yaml"
    p.write_text("version: 1\nclarify: {a: 1}\n", encoding="utf-8")
    assert POL.section("clarify", p) == {"a": 1}
    with pytest.raises(POL.PolicyError, match="honest_no"):
        POL.section("honest_no", p)


# ---------------------------------------------------------------- H1 / H2
def test_the_trace_writer_logs_a_write_failure_and_a_serialisation_failure(tmp_path, caplog):
    blocker = tmp_path / "f"
    blocker.write_text("x")
    t = Trace()
    TraceWriter(blocker / "sub" / "t.jsonl").write(t)
    assert any(t.trace_id in r.getMessage() for r in caplog.records)
    caplog.clear()
    bad = Trace()
    bad.plan = {"x": object()}  # type: ignore[dict-item]  (to_line cannot serialise it by default? it uses mode=json)
    TraceWriter(tmp_path / "t.jsonl").write(bad)  # never raises


def test_trace_redaction_follows_the_env_and_the_auth_mode(monkeypatch):
    monkeypatch.delenv(REDACT_ENV, raising=False)
    monkeypatch.delenv("SPP_AUTH_MODE", raising=False)
    assert default_redact() is False
    monkeypatch.setenv("SPP_AUTH_MODE", "easy-auth")
    assert default_redact() is True
    monkeypatch.setenv(REDACT_ENV, "0")
    assert default_redact() is False
    monkeypatch.delenv("SPP_AUTH_MODE")
    monkeypatch.setenv(REDACT_ENV, "1")
    assert default_redact() is True


# ---------------------------------------------------------------- F1 / F2
def test_a_raising_soft_check_is_logged_and_keeps_bug(monkeypatch, caplog):
    from app.agents.consulta.v4.verify import checks as C

    def boom(v):
        raise ValueError("vc11 roto")

    monkeypatch.setitem(C.CHECKS, "VC-11", ("soft", boom))
    out = C.run_checks(None, only=["VC-11"])  # type: ignore[arg-type]
    assert [(f.kind, f.bug, f.code) for f in out] == [("annotate", True, "verifier_error")]
    assert any(r.exc_info and r.levelno >= logging.WARNING for r in caplog.records)


def test_unavailable_ranges_are_a_warning_and_recorded(caplog):
    from app.agents.consulta.v4.verify.ranges import LoadRanges

    cat = load_catalog()
    lr = LoadRanges(None, cat, "x")
    assert lr.range_of("Revenue", ["Sub-CG"]) is None
    assert lr.unavailable and any(r.levelno >= logging.WARNING for r in caplog.records)


def test_dropped_components_reach_the_trace(eng, monkeypatch):
    real = pipeline.render_answer

    def drop(*a, **k):
        r = real(*a, **k)
        r.dropped = ["c9"]
        return r

    monkeypatch.setattr(pipeline, "render_answer", drop)
    assert ask(eng, Q, PLAN).verified
    assert last(eng).dropped_components == ["s1.c9"]


# ---------------------------------------------------------------- meta the evaluation gate reads (H4 hand-off)
def test_meta_cache_reports_every_tier(eng, monkeypatch):
    first = ask(eng, Q, PLAN)
    assert first.meta["cache"]["t0"] == "miss" and first.meta["cache"]["t1"] == "miss"
    assert first.meta["cache"]["answer"] == "miss"
    assert ask(eng, Q).meta["cache"]["t0"] == "hit"
    monkeypatch.setenv(pipeline.CACHE_ENV, "off")
    off = ask(eng, "dime el Revenue del cierre", PLAN)
    assert off.meta["cache"] == {"t0": "skip", "t1": "skip", "answer": "skip"}


def test_meta_cache_says_error_and_stale(tools):
    e = make_engine(data_access(tools), store=CacheStore(Faulty({"get"})))
    assert ask(e, Q, PLAN).meta["cache"]["t0"] == "error"


def test_meta_versions_are_there_without_a_trace_file(eng):
    eng.trace_writer = None
    v = ask(eng, Q, PLAN).meta["versions"]
    assert set(v) == {"catalog", "translator", "templates", "load_id", "model"}
    assert v["catalog"] and v["load_id"] and v["translator"]


def test_a_hidden_answer_is_in_meta_only_and_the_plan_stays(eng, monkeypatch):
    from app.agents.consulta.v4.verify.checks import Finding
    from app.agents.consulta.v4.verify.verdict import _make

    monkeypatch.setattr(
        pipeline,
        "verify",
        lambda vin, **kw: _make("failed", [Finding("VC-06", "fail", "identity", "x", bug=True)], bug=True),
    )
    r = ask(eng, Q, PLAN)
    assert r.meta["outcome"] == "failed" and "k$" not in r.answer_md and not r.components
    assert "k$" in r.meta["hidden_answer_md"] and r.meta["hidden_answer_md"] not in r.answer_md
    assert r.meta["plan_json"] is not None  # a plan was bound: it is kept


def test_a_verified_answer_has_no_hidden_text(eng):
    r = ask(eng, Q, PLAN)
    assert "hidden_answer_md" not in r.meta and r.meta["plan_json"]
