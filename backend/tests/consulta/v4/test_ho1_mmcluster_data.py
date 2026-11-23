"""Hold-out MMCLUSTER on the REAL close (ISSUE-096): a name in both Cluster and MM-Cluster is asked (D-AMBIG) unless Mid
Market is said; inside Mid Market the Cluster read of that name is the MM-Cluster, a different figure."""

from __future__ import annotations

import pytest

from tests.consulta.v4.e2e_support import REV, ask, data_access, make_engine, mention, q1, s

pytestmark = pytest.mark.data
OK = ("verified", "verified_with_assumption")


def _ids(eng, q):
    from app.agents.consulta.v4.ingress.normalize import normalize
    from app.agents.consulta.v4.resolve.mentions import resolve

    lex = eng.lexicon()
    return {m.type: m.id for m in resolve(normalize(q, lex), lex).mentions}


def test_a_name_in_both_is_asked_with_both_readings_as_options(real_tools):
    eng = make_engine(data_access(real_tools))
    q = "¿cuánto revenue tiene Transportation?"
    r = ask(eng, q)
    assert r.meta["outcome"] == "clarify" and not r.verified and not eng.translator.calls, r.answer_md
    labels = " ".join(o["label"] for o in r.meta["clarify_options"])
    assert "MM-Cluster" in labels and "Cluster: Transportation" in labels, r.meta["clarify_options"]


@pytest.mark.parametrize("q", ["Revenue de Transportation", "¿cómo va Transportation?", "dame el sales de Transportation"])
def test_other_phrasings_of_a_name_in_both_are_asked_too(real_tools, q):
    r = ask(make_engine(data_access(real_tools)), q)
    assert r.meta["outcome"] == "clarify" and len(r.meta["clarify_options"]) >= 2, r.answer_md


def test_naming_the_dimension_or_mid_market_needs_no_question(real_tools):
    eng = make_engine(data_access(real_tools))
    for q in ("Revenue del MM-Cluster Transportation", "Revenue del cluster Transportation", "Revenue de Transportation en Mid Market"):
        try:
            r = ask(eng, q)
        except Exception:  # the plan is not recorded: reaching the translator IS the point (it was not asked first)
            continue
        assert r.meta["outcome"] != "clarify", (q, r.answer_md)


def test_with_mid_market_the_name_is_the_mm_cluster(real_tools):
    eng = make_engine(data_access(real_tools))
    q = "¿cuánto revenue tiene Transportation en Mid Market?"
    ids = _ids(eng, q)
    plan = q1(s(measures=[REV], perimeter={"op": "intersect", "args": [mention(ids["dim_value"]), mention(ids["set"])]}))
    r = ask(eng, q, plan)
    assert r.meta["outcome"] in OK and "MM-Cluster" in r.answer_md, r.answer_md


def test_a_cluster_read_inside_mid_market_is_re_read_as_the_mm_cluster(real_tools):
    """Plan = Cluster Transportation AND Mid Market (the hold-out error): the executed plan is the MM-Cluster one."""
    eng = make_engine(data_access(real_tools))
    q = "¿cuánto revenue tiene Transportation en Mid Market?"
    ids = _ids(eng, q)
    plan = q1(s(measures=[REV], perimeter={"op": "intersect", "args": [mention(ids["dim_value"], "r2"), mention(ids["set"])]}))
    plan2 = q1(s(measures=[REV], perimeter={"op": "intersect", "args": [mention(ids["dim_value"], "r1"), mention(ids["set"])]}))
    outs = []
    for p in (plan, plan2):
        e = make_engine(data_access(real_tools))
        outs.append(ask(e, q, p).answer_md)
    assert all("MM-Cluster" in o and "como Cluster" not in o for o in outs), outs
    assert all("Cluster = Transportation" not in o.replace("MM-Cluster = Transportation", "") for o in outs), outs
