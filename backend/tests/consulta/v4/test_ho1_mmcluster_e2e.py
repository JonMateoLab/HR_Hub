"""Hold-out MMCLUSTER (ISSUE-096): inside Mid Market the grouping is the MM-Cluster, never the Cluster. The code re-reads a
plan that groups by Cluster over Mid Market (or filters a Cluster value next to it) as the MM-Cluster, on the plan that is
executed; a name that exists in both (and no Mid Market in sight) is ASKED (D-AMBIG). Synthetic close: Cluster CL-<x>,
MM-Cluster MM-<x> (x = Top Client, LS, I&S, 0), all inside Segment MM-PRD."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.qpl.mmcluster import mm_cluster_family
from app.agents.consulta.v4.qpl.schema import Axis, PFilter, PIntersect, PSet, Query, Step
from tests.consulta.v4.e2e_support import REV, ask, data_access, make_engine, mention, q1, s

OK = ("verified", "verified_with_assumption")
CLUSTER = [{"kind": "dim", "name": "Cluster"}]


@pytest.mark.parametrize(
    "q", ["revenue por cluster en mid market", "¿cómo se reparte el revenue de Mid Market por cluster?", "revenue por cluster dentro de MM"]
)
def test_the_cluster_axis_inside_mid_market_is_the_mm_cluster(tools, q):
    eng = make_engine(data_access(tools))
    plan = q1(s("ranking", measures=[REV], perimeter=mention("m3"), group_by=CLUSTER, limit=5))
    # the mention ids differ by phrasing: find the Mid Market one from the table
    from app.agents.consulta.v4.ingress.normalize import normalize
    from app.agents.consulta.v4.resolve.mentions import resolve

    lex = eng.lexicon()
    mm = next(m.id for m in resolve(normalize(q, lex), lex).mentions if m.type == "set")
    plan = q1(s("ranking", measures=[REV], perimeter=mention(mm), group_by=CLUSTER, limit=5))
    r = ask(eng, q, plan)
    assert r.meta["outcome"] in OK, r.answer_md
    assert "MM-" in r.answer_md and "CL-" not in r.answer_md, r.answer_md


def test_without_mid_market_the_cluster_axis_stays_the_cluster(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "revenue por cluster", q1(s("ranking", measures=[REV], group_by=CLUSTER, limit=5)))
    assert r.meta["outcome"] in OK and "CL-" in r.answer_md and "MM-" not in r.answer_md, r.answer_md


# ---- the pure rewrite: a value only counts when it IS an MM-Cluster
def _q(perimeter, group_by=()):
    return Query(steps=(Step(id="s1", output="ranking", measures=(), perimeter=perimeter, group_by=tuple(group_by)),))


def test_a_cluster_value_that_is_an_mm_cluster_is_re_read_next_to_mid_market(tools):
    cat = make_engine(data_access(tools)).cat
    q = _q(PIntersect(args=(PSet(name="mid_market"), PFilter(dim="Cluster", values=("Foo",)))))
    out = mm_cluster_family(q, cat, ["foo", "Bar"]).steps[0].perimeter
    assert out.args[1] == PFilter(dim="MM-Cluster", values=("Foo",))


def test_a_cluster_value_that_only_exists_in_cluster_is_left_alone(tools):
    cat = make_engine(data_access(tools)).cat
    q = _q(PIntersect(args=(PSet(name="mid_market"), PFilter(dim="Cluster", values=("Foo",)))))
    assert mm_cluster_family(q, cat, ["Bar"]) == q


def test_a_plan_outside_mid_market_is_never_touched(tools):
    cat = make_engine(data_access(tools)).cat
    q = _q(PFilter(dim="Cluster", values=("Foo",)), [Axis(kind="dim", name="Cluster")])
    assert mm_cluster_family(q, cat, ["Foo"]) == q
