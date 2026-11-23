"""T0 / T1 / answer caches: key sensitivity, admission after 2 verifications (RV-2), retirement hooks, persistence."""

from __future__ import annotations

import dataclasses
from datetime import date

import pytest

from app.agents.consulta.v4.cache.store import (
    AnswerKey,
    CacheStore,
    MemoryBackend,
    SqliteBackend,
    T0Key,
    T1Key,
    catalog_version,
    digest,
    state_digest,
)
from app.agents.consulta.v4.qpl.bind import BoundTurn
from app.agents.consulta.v4.qpl.canonical import plan_hash
from app.agents.consulta.v4.qpl.schema import parse_turn_plan

PLAN = {
    "type": "query",
    "steps": [{"id": "s1", "output": "valor", "perimeter": {"op": "mention", "id": "m1"}}],
}
OTHER = {
    "type": "query",
    "steps": [{"id": "s1", "output": "ranking", "perimeter": {"op": "mention", "id": "m1"}}],
}
SLOTS = (("m1", "CLIENTE"), ("m2", "VS:plan"))
BOUND = BoundTurn(plan=parse_turn_plan({"type": "query", "steps": [{"id": "s1", "output": "valor"}]}))


@pytest.fixture(params=["memory", "sqlite", "sqlite-file"])
def store(request, tmp_path):
    b = {
        "memory": MemoryBackend,
        "sqlite": lambda: SqliteBackend(":memory:"),
        "sqlite-file": lambda: SqliteBackend(tmp_path / "c.sqlite"),
    }[request.param]()
    return CacheStore(b)


T0 = T0Key("como va airbus", "sd", "cd", "cat1", "lex1", "tr1", "3.0")
T1 = T1Key("como va ⟨CLIENTE⟩ ⟨VS:plan⟩", "CLIENTE|VS:plan#sin_foco", "cat1", "tr1", "3.0")
ANS = AnswerKey("ph", "load1", "eng1", "tpl1")


def test_every_t0_component_changes_the_key():
    base = T0.digest
    for f in dataclasses.fields(T0):
        assert dataclasses.replace(T0, **{f.name: getattr(T0, f.name) + "x"}).digest != base, f.name
    assert dataclasses.replace(T0).digest == base


def test_every_t1_and_answer_component_changes_the_key():
    for key in (T1, ANS):
        for f in dataclasses.fields(key):
            assert dataclasses.replace(key, **{f.name: getattr(key, f.name) + "x"}).digest != key.digest, (
                f.name
            )


def test_tiers_never_collide():
    same = ("a", "b", "c", "d", "e")
    assert T1Key(*same[:4]).digest != AnswerKey(*same[:4]).digest


def test_t1_key_ignores_lexicon_and_state_but_t0_does_not():
    assert "lexicon_hash" not in {f.name for f in dataclasses.fields(T1Key)}
    assert {"state_digest", "context_digest", "lexicon_hash"} <= {f.name for f in dataclasses.fields(T0Key)}


def test_catalog_version_follows_the_yaml_and_state_digest_the_focus():
    assert catalog_version() == catalog_version() and len(catalog_version()) == 16
    assert state_digest(None) != state_digest(BOUND) and state_digest(BOUND, ["a", "b"]) != state_digest(
        BOUND, ["b", "a"]
    )
    assert digest({"a": 1, "b": 2}) == digest({"b": 2, "a": 1})


def test_t0_only_after_a_verified_verdict(store):
    for bad in ("failed", "unverified", "clarify", "honest_no", "unavailable"):
        assert store.put_t0(T0, BOUND, bad) is False
    assert store.get_t0(T0) is None
    assert store.put_t0(T0, BOUND, "verified_with_assumption") is True
    got = store.get_t0(T0)
    assert got == BOUND and got.bound_hash == BOUND.bound_hash
    assert store.get_t0(dataclasses.replace(T0, lexicon_hash="other")) is None
    assert store.stats["t0_hit"] == 1 and store.stats["t0_miss"] == 2


def test_t1_enters_only_after_two_verified_verdicts_with_the_same_plan(store):
    assert store.observe_t1(T1, SLOTS, PLAN, "verified", "a") == "candidate"
    assert store.get_t1(T1, SLOTS) is None  # one verification is not enough
    assert (
        store.observe_t1(T1, SLOTS, PLAN, "failed") == "candidate"
    )  # a bad verdict neither counts nor resets
    assert (
        store.observe_t1(T1, SLOTS, PLAN, "verified_with_assumption") == "candidate"
    )  # only `verified` counts
    assert store.observe_t1(T1, SLOTS, PLAN, "verified", "b") == "active"
    hit = store.get_t1(T1, SLOTS)
    assert (
        hit and hit.plan == PLAN and hit.relative_hash == plan_hash(parse_turn_plan(PLAN)) and not hit.pinned
    )


def test_t1_a_different_plan_restarts_the_count(store):
    store.observe_t1(T1, SLOTS, PLAN, "verified", "a")
    assert store.observe_t1(T1, SLOTS, OTHER, "verified", "a") == "candidate"
    assert store.get_t1(T1, SLOTS) is None
    assert store.observe_t1(T1, SLOTS, OTHER, "verified", "b") == "active"
    assert store.get_t1(T1, SLOTS).plan == OTHER


def test_t1_hit_needs_the_same_slots(store):
    store.seed_t1(T1, SLOTS, PLAN)
    assert store.get_t1(T1, SLOTS)
    assert store.get_t1(T1, (("m1", "CLIENTE"), ("m2", "VS:plan"), ("m3", "~"))) is None


def test_seed_is_active_and_pinned(store):
    store.seed_t1(T1, SLOTS, PLAN)
    assert store.get_t1(T1, SLOTS).pinned


def test_thumbs_down_retires_t0_and_t1_and_a_tombstone_blocks_readmission(store):
    store.put_t0(T0, BOUND, "verified")
    store.seed_t1(T1, SLOTS, PLAN)
    store.thumbs_down(t0=T0, t1=T1)
    assert store.get_t0(T0) is None and store.get_t1(T1, SLOTS) is None
    assert store.t1_entry(T1)["status"] == "retired" and store.t1_entry(T1)["retired_reason"] == "thumbs_down"
    for _ in range(3):
        assert store.observe_t1(T1, SLOTS, PLAN, "verified") == "retired"
    assert store.get_t1(T1, SLOTS) is None
    assert store.reinstate_t1(T1) and store.observe_t1(T1, SLOTS, PLAN, "verified") == "candidate"


def test_audit_retires_after_two_consecutive_disagreements(store):
    store.observe_t1(T1, SLOTS, PLAN, "verified", "a")
    store.observe_t1(T1, SLOTS, PLAN, "verified", "b")
    cold = plan_hash(parse_turn_plan(OTHER))
    rel = plan_hash(parse_turn_plan(PLAN))
    assert store.record_audit(T1.digest, cold) == "discrepancy"
    assert store.record_audit(T1.digest, rel) == "agree"  # a good night resets the run
    assert store.record_audit(T1.digest, cold) == "discrepancy"
    assert store.record_audit(T1.digest, cold) == "retired"
    assert store.get_t1(T1, SLOTS) is None and store.t1_entry(T1)["retired_reason"] == "audit"


def test_audit_never_retires_a_pinned_seed_and_samples_every_template_within_a_week(store):
    store.seed_t1(T1, SLOTS, PLAN)
    assert store.record_audit(T1.digest, "different") == "discrepancy"
    assert store.record_audit(T1.digest, "different") == "discrepancy"
    assert store.get_t1(T1, SLOTS)
    keys = []
    for i in range(40):
        k = T1Key(f"d{i}", "s", "c", "t")
        store.observe_t1(k, SLOTS, PLAN, "verified", "a")
        store.observe_t1(k, SLOTS, PLAN, "verified", "b")
        keys.append(k.digest)
    seen = {k for d in range(7) for k in store.audit_sample(date(2026, 11, 2 + d), n=50)}
    assert seen == set(
        keys
    )  # the pinned seed is never audited; every other active template is, within 7 nights
    assert store.audit_sample(date(2026, 11, 2)) == store.audit_sample(date(2026, 11, 2))


def test_answer_cache_round_trip_and_version_change_misses(store):
    assert store.get_answer(ANS) is None
    store.put_answer(ANS, {"answer_md": "x", "verdict": {"outcome": "verified"}})
    assert store.get_answer(ANS)["answer_md"] == "x"
    assert store.get_answer(dataclasses.replace(ANS, load_id="load2")) is None
    assert store.get_answer(dataclasses.replace(ANS, templates_version="tpl2")) is None


def test_sqlite_persists_across_instances(tmp_path):
    p = tmp_path / "x" / "cache.sqlite"
    a = CacheStore(SqliteBackend(p))
    a.put_t0(T0, BOUND, "verified")
    a.seed_t1(T1, SLOTS, PLAN)
    b = CacheStore(SqliteBackend(p))
    assert b.get_t0(T0) == BOUND and b.get_t1(T1, SLOTS)


def test_default_db_lives_under_gitignored_data():
    from app.agents.consulta.v4.cache.store import DEFAULT_DB

    assert DEFAULT_DB.parent.name == "data"


def test_t1_one_user_repeating_a_question_never_admits_a_global_template(store):
    """L3: 5 verifications by the same user stay a candidate; a second distinct user activates it."""
    for _ in range(5):
        assert store.observe_t1(T1, SLOTS, PLAN, "verified", "a") == "candidate"
    assert store.get_t1(T1, SLOTS) is None
    assert store.observe_t1(T1, SLOTS, PLAN, "verified", "b") == "active"
    assert store.get_t1(T1, SLOTS)
    users = store.t1_entry(T1)["users"]
    assert len(users) == 2 and "a" not in users and "b" not in users  # hashes, not ids


def test_t1_anonymous_verdicts_count_as_one_user(store):
    assert [store.observe_t1(T1, SLOTS, PLAN, "verified") for _ in range(3)] == ["candidate"] * 3


def test_t1_never_counts_a_question_with_an_unresolved_span(store):
    unk = (*SLOTS, ("u1", "DESCONOCIDO"))
    for u in ("a", "b", "c"):
        assert store.observe_t1(T1, unk, PLAN, "verified", u) == "none"
    assert store.t1_entry(T1) is None
    assert store.observe_t1(T1, SLOTS, PLAN, "verified", "a", blocked=True) == "none"
