"""The verifier's single re-translation (design §8.4), end to end on the SYNTHETIC close with replayed plans.

Hardening H2 (coverage C1, C2): a real VC failure reaches the repair prompt with its code, the rejected plan and the
forbidden hash; an identical retry plan ends in the fallback; a cached entry that fails verification is retired; an LLM
outage DURING the retry is the fallback with the first verdict, never `unavailable`.
"""

from __future__ import annotations

import pytest

from app.agents.consulta.v2.llm import LlmTimeout
from app.agents.consulta.v4 import pipeline
from app.agents.consulta.v4.cache.store import TIER_ANSWER, TIER_T0, TIER_T1
from app.agents.consulta.v4.ingress.normalize import normalize
from app.agents.consulta.v4.resolve.mentions import resolve
from app.agents.consulta.v4.resolve.signature import delexicalise, state_shape
from app.agents.consulta.v4.translate.backends import replay_key
from app.agents.consulta.v4.verify.checks import Finding
from app.agents.consulta.v4.verify.verdict import RetryDecision, _make
from tests.consulta.v4.e2e_support import REV, ask, data_access, make_engine, q1, s

Q = "¿Cuánto es el Revenue?"
BAD_CODE = "VC-04:bad_scope"


@pytest.fixture()
def eng(tools):
    return make_engine(data_access(tools))


def _record_retry(eng, question, plan):
    lex = eng.lexicon()
    d = delexicalise(resolve(normalize(question, lex), lex), state_shape(None, ()))
    eng.translator.record(replay_key(d.delex, d.signature + "|retry"), plan)


def _fail_first(monkeypatch, forbid="deadbeef", n=1):
    """The first plan is rejected with a plan fault (and again when it is re-verified after a retry that produced
    nothing); any other plan is verified for real."""
    real, state = pipeline.verify, {"plan": None}

    def fake(vin, **kw):
        if state["plan"] is None:
            state["plan"] = vin.plan
        if vin.plan == state["plan"] and kw.get("attempt") == 0:
            rd = RetryDecision((BAD_CODE,), forbid, bool(kw.get("from_cache")))
            return _make("failed", [Finding("VC-04", "fail", "bad_scope", "x")], retry=rd)
        if vin.plan == state["plan"]:
            return _make("failed", [Finding("VC-04", "fail", "bad_scope", "x")])
        return real(vin, **kw)

    monkeypatch.setattr(pipeline, "verify", fake)


def _spy_prompts(eng):
    prompts, real = [], eng.translator.translate

    def spy(system, user, **kw):
        prompts.append((kw.get("key", ""), user))
        return real(system, user, **kw)

    eng.translator.translate = spy
    return prompts


def test_a_real_vc_failure_reaches_the_repair_prompt_with_its_code_and_the_forbidden_hash(eng, monkeypatch):
    _fail_first(monkeypatch, forbid="deadbeef")
    prompts = _spy_prompts(eng)
    _record_retry(eng, Q, q1(s(measures=[REV, {"key": "Sales"}])))
    r = ask(eng, Q, q1(s(measures=[REV])))
    assert r.meta["outcome"] == "verified" and len(prompts) == 2
    retry_prompt = prompts[1][1]
    assert "VC-04" in retry_prompt and BAD_CODE in retry_prompt  # the failure code
    assert "deadbeef" in retry_prompt  # the forbidden hash
    assert '"Revenue"' in retry_prompt  # the REJECTED plan, not a placeholder
    assert "(plan anterior rechazado por el verificador)" not in retry_prompt


def test_an_identical_retry_plan_gives_the_fallback(eng, monkeypatch):
    plan = q1(s(measures=[REV]))
    captured = {}
    real_bind = pipeline.bind

    def spy_bind(p, *a, **k):  # the hash `check` will compute for the same plan
        b = real_bind(p, *a, **k)
        captured.setdefault("h", pipeline.plan_hash(b.plan))
        return b

    monkeypatch.setattr(pipeline, "bind", spy_bind)
    real_verify, first = pipeline.verify, {}

    def fake(vin, **kw):
        if "p" not in first:
            first["p"] = vin.plan
        if vin.plan == first["p"]:
            rd = RetryDecision((BAD_CODE,), captured["h"], False) if kw.get("attempt") == 0 else None
            return _make("failed", [Finding("VC-04", "fail", "bad_scope", "x")], retry=rd)
        return real_verify(vin, **kw)

    monkeypatch.setattr(pipeline, "verify", fake)
    _record_retry(eng, Q, plan)  # the translator returns the SAME plan again
    r = ask(eng, Q, plan)
    assert r.meta["outcome"] == "failed" and not r.verified and not r.components and "k$" not in r.answer_md


def test_a_cached_entry_that_fails_verification_is_retired(eng, monkeypatch):
    plan = q1(s(measures=[REV]))
    assert ask(eng, Q, plan).meta["outcome"] == "verified"
    backend = eng.store.backend
    assert backend.keys(TIER_T0) and backend.keys(TIER_T1)
    for k in backend.keys(TIER_ANSWER):  # the answer cache would replay it unverified: this test is about T0/T1
        backend.delete(TIER_ANSWER, k)
    _fail_first(monkeypatch)
    _record_retry(eng, Q, q1(s(measures=[{"key": "Inventada"}])))  # the retry cannot be validated either
    r = ask(eng, Q)  # served from T0, then rejected by the verifier
    assert r.meta["outcome"] == "failed"
    assert backend.keys(TIER_T0) == []  # the exact entry is gone
    assert all(backend.get(TIER_T1, k)["status"] == "retired" for k in backend.keys(TIER_T1))


def test_an_llm_outage_on_the_retry_is_the_fallback_not_unavailable(eng, monkeypatch):
    _fail_first(monkeypatch)
    written = []

    class W:
        def write(self, trace):
            written.append(trace)

    eng.trace_writer = W()
    real = eng.translator.translate

    def flaky(system, user, **kw):
        if "Tu plan anterior no es válido" in user:  # the repair prompt
            raise LlmTimeout("tiempo de espera agotado")
        return real(system, user, **kw)

    eng.translator.translate = flaky
    r = ask(eng, Q, q1(s(measures=[REV])))
    assert r.error is None and r.meta["outcome"] == "failed" and not r.verified
    assert not r.components and "k$" not in r.answer_md
    assert any(e.startswith("retry_llm_unavailable") for e in written[0].errors)  # why, in the trace
