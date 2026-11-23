"""DT-1 at the translator level: question -> mentions -> examples -> (replayed) translation -> bind -> caches, 3 times."""

from __future__ import annotations

import itertools

from app.agents.consulta.v4.cache.store import CacheStore, MemoryBackend, T0Key, T1Key, catalog_version
from app.agents.consulta.v4.ingress.normalize import normalize
from app.agents.consulta.v4.qpl import validate
from app.agents.consulta.v4.qpl.bind import bind, validation_context
from app.agents.consulta.v4.resolve.mentions import resolve
from app.agents.consulta.v4.resolve.signature import delexicalise
from app.agents.consulta.v4.translate.backends import ReplayTranslator, replay_key
from app.agents.consulta.v4.translate.examples import default_library
from app.agents.consulta.v4.translate.prompt import build_system_prompt, build_user_prompt

Q = "¿Cómo va Airbus frente al plan?"
PLAN = {"type": "query", "steps": [{"id": "s1", "output": "valor", "measures": [{"key": "Revenue"}, {"key": "Revenue", "vs": {"base": "plan", "form": "abs"}}],
        "perimeter": {"op": "mention", "id": "m1"}}]}  # fmt: skip


_USERS = itertools.count()


def turn(lex, cat, store, tr):
    nq = normalize(Q, lex)
    t = resolve(nq, lex)
    d = delexicalise(t)
    t0 = T0Key(nq.folded, "sd", "cd", catalog_version(), t.lexicon_hash, tr.version)
    hit = store.get_t0(t0)
    if hit:
        return hit, "t0"
    t1k = T1Key(d.delex, d.signature, catalog_version(), tr.version)
    t1 = store.get_t1(t1k, d.slots)
    if t1:
        plan, src = t1.plan, "t1"
    else:
        user = build_user_prompt(Q, d, t, default_library().retrieve(d.delex, d.signature))
        ctx = validation_context(t)
        res = tr.translate(
            build_system_prompt(cat),
            user,
            key=replay_key(d.delex, d.signature),
            check=lambda p: validate(p, cat, ctx),
        )
        plan, src = res.plan.model_dump(mode="json"), "llm"
    b = bind(plan, t, cat)
    store.observe_t1(t1k, d.slots, plan, "verified", f"u{next(_USERS)}")  # a different user each turn (L3)
    store.put_t0(t0, b, "verified")
    return b, src


def test_three_runs_same_bound_turn_and_the_llm_is_asked_once(lex, cat):
    d = delexicalise(resolve(normalize(Q, lex), lex))
    tr = ReplayTranslator({replay_key(d.delex, d.signature): PLAN})
    store = CacheStore(MemoryBackend())
    runs = [turn(lex, cat, store, tr) for _ in range(3)]
    assert [s for _, s in runs] == ["llm", "t0", "t0"]
    assert len({b.bound_hash for b, _ in runs}) == 1 and len(tr.calls) == 1


def test_a_second_client_with_the_same_form_reuses_the_template_after_two_verifications(lex, cat):
    """Airbus verified twice (cold T0 each time via different state digests) -> T1 active -> Grifols needs no LLM."""
    nq = normalize(Q, lex)
    t = resolve(nq, lex)
    d = delexicalise(t)
    store = CacheStore(MemoryBackend())
    k = T1Key(d.delex, d.signature, catalog_version(), "tr")
    store.observe_t1(k, d.slots, PLAN, "verified", "u1")
    store.observe_t1(k, d.slots, PLAN, "verified", "u2")
    g = resolve(normalize("¿Cómo va Grifols frente al plan?", lex), lex)
    dg = delexicalise(g)
    hit = store.get_t1(T1Key(dg.delex, dg.signature, catalog_version(), "tr"), dg.slots)
    assert (
        hit
        and bind(hit.plan, g, cat).plan.steps[0].perimeter.values
        != bind(PLAN, t, cat).plan.steps[0].perimeter.values
    )
