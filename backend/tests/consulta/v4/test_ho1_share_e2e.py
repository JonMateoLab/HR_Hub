"""Hold-out SHARE (ISSUE-094): a share / weight is never 100 % of itself. A «composición» with no axis (the translator's
reading of «qué % es X» / «cuánto pesa X»: the perimeter IS the entity) is rewritten by the code to a composition of the
entity's own axis over the WIDER perimeter the question names, else the whole close, and the denominator is said. Two atoms of
the same rank with no wider perimeter are asked, never guessed. Synthetic close: Revenue 2.350 = Top Client 1.000, LS 800,
I&S 500, «0» 50; CLIENT-A and CLIENT-B each hold half of every Sub-CG."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.qpl.schema import Axis, PFilter, PIntersect, PSet, Query, Step
from app.agents.consulta.v4.qpl.share import share_fix
from tests.consulta.v4.e2e_support import REV, ask, data_access, make_engine, mention, q1, s

OK = ("verified", "verified_with_assumption")
COMP = lambda **kw: q1(s("composicion", measures=[REV], **kw))  # noqa: E731


@pytest.mark.parametrize(
    "q", ["¿Cuánto pesa CLIENT-A?", "¿Qué % del revenue es CLIENT-A?", "qué porcentaje del revenue supone CLIENT-A", "peso de CLIENT-A en el revenue"]
)
def test_the_weight_of_a_client_is_over_the_whole_close_and_says_so(tools, q):
    eng = make_engine(data_access(tools))
    r = ask(eng, q, COMP(perimeter=mention("m2")))
    assert r.meta["outcome"] in OK and r.verified, r.answer_md
    assert "100,00 %" not in r.answer_md and "50,00 %" in r.answer_md, r.answer_md
    assert "todo el cierre" in r.answer_md, r.answer_md  # the denominator is declared
    assert "CLIENT-A" in r.answer_md and "CLIENT-B" in r.answer_md, r.answer_md


def test_a_wider_perimeter_the_question_names_is_the_denominator(tools):
    eng = make_engine(data_access(tools))
    plan = COMP(perimeter={"op": "intersect", "args": [mention("m2"), mention("m3")]})
    r = ask(eng, "¿qué % del revenue de LS es CLIENT-A?", plan)
    assert r.meta["outcome"] in OK, r.answer_md
    assert "100,00 %" not in r.answer_md and "50,00 %" in r.answer_md, r.answer_md
    assert "LS" in r.answer_md and "CLIENT-A" in r.answer_md, r.answer_md


def test_a_set_is_weighed_by_the_axis_it_is_made_of(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "¿qué % del revenue es Top Client?", COMP(perimeter=mention("m2")))
    assert r.meta["outcome"] in OK, r.answer_md
    assert "100,00 %" not in r.answer_md and "Top Client" in r.answer_md, r.answer_md
    assert "42,55 %" in r.answer_md, r.answer_md  # 1.000 / 2.350


def test_a_composition_with_an_axis_is_left_alone(tools):
    eng = make_engine(data_access(tools))
    plan = COMP(group_by=[{"kind": "dim", "name": "Sub-CG"}])
    r = ask(eng, "reparto del revenue por Sub-CG", plan)
    assert r.meta["outcome"] in OK and "Calculo el peso" not in r.answer_md, r.answer_md


# ---- the pure rewrite, with the shapes the e2e cannot produce
def _step(perimeter):
    return Query(steps=(Step(id="s1", output="composicion", measures=(), perimeter=perimeter),))


def test_two_same_rank_entities_and_no_wider_perimeter_are_asked_not_guessed(tools):
    eng = make_engine(data_access(tools))
    q = _step(PIntersect(args=(PFilter(dim="Sub-CG", values=("LS",)), PFilter(dim="Cluster", values=("CL-LS",)))))
    fix = share_fix(q, eng.cat)
    assert fix is not None and fix.query is None and len(fix.options) == 2, fix


def test_the_finest_entity_wins_and_the_rest_is_the_denominator(tools):
    eng = make_engine(data_access(tools))
    ls = PFilter(dim="Sub-CG", values=("LS",))
    cl = PFilter(dim="Master Client Level 1 Name", values=("CLIENT-A",))
    fix = share_fix(_step(PIntersect(args=(ls, cl))), eng.cat)
    st = fix.query.steps[0]
    assert st.group_by == (Axis(kind="dim", name="Master Client Level 1 Name"),) and st.perimeter == ls
    assert fix.focus == ("CLIENT-A",)


def test_a_block_is_weighed_by_the_block_axis(tools):
    eng = make_engine(data_access(tools))
    fix = share_fix(_step(PSet(name="responsable_block", member="NS")), eng.cat)
    assert fix.query.steps[0].group_by == (Axis(kind="set", name="responsable_block"),) and fix.focus == ("NS",)
