"""Hold-out FU-BIND, the verifier side (VC-15 / VC-16): two bindings a translator plan could still get wrong and show as
verified. Unit lane: typed plans and mention types, no figures; invented names."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.qpl import ValidationContext
from app.agents.consulta.v4.qpl.validate import MentionInfo
from app.agents.consulta.v4.state.patches import recognize_followup
from app.agents.consulta.v4.verify.checks import run_checks
from tests.consulta.v4.state.helpers import bound, convo, filt, m_metric, q
from tests.consulta.v4.state.test_recognizers import valor
from tests.consulta.v4.verify._fakes import Env, query, step

CLUSTER = {"kind": "dim", "name": "Cluster"}
CCI_PLAN = {"key": "CCI%", "vs": {"base": "plan", "form": "pp"}}


def vin(plan, question, *pairs, focus=None, patch=None):
    ms = {f"m{i}": MentionInfo(f"m{i}", t, v, label=v or t) for i, (t, v) in enumerate(pairs, 1)}
    ctx = ValidationContext(level="bound", focus=focus, mentions=ms)
    i = Env(plan=plan, ctx=ctx, patch=patch).input()
    return type(i)(**{**i.__dict__, "question": question, "prior_turns": 1})


def fails(i, check):
    return [f.code for f in run_checks(i) if f.check == check and f.kind == "fail"]


ONE_ROW = bound("ranking", measures=[{"key": "Revenue"}], group_by=[CLUSTER], order={"by": {"key": "Revenue"}, "dir": "desc"}, limit=1)


@pytest.mark.parametrize("question", ["su cci vs plan", "¿y su CCI% frente al plan?", "y sus sales"])
def test_a_possessive_after_one_row_answered_with_a_list_lost_its_subject(question):
    five = query(step(output="ranking", measures=[CCI_PLAN], group_by=[CLUSTER], order={"by": CCI_PLAN, "dir": "asc"}, limit=5))
    assert fails(vin(five, question, ("metric", "CCI%"), ("anaphora", None), focus=ONE_ROW), "VC-16") == ["follow_up_subject_lost"]


def test_a_possessive_after_one_row_answered_with_that_row_passes():
    one = query(step(output="ranking", measures=[CCI_PLAN], group_by=[CLUSTER], order={"by": CCI_PLAN, "dir": "asc"}, limit=1))
    assert fails(vin(one, "su cci vs plan", ("metric", "CCI%"), ("anaphora", None), focus=ONE_ROW), "VC-16") == []


def test_a_plural_question_after_one_row_is_not_a_lost_subject():
    five = query(step(output="ranking", measures=[CCI_PLAN], group_by=[CLUSTER], order={"by": CCI_PLAN, "dir": "asc"}, limit=5))
    assert "follow_up_subject_lost" not in fails(vin(five, "y los 5 mayores en cci", ("metric", "CCI%"), focus=ONE_ROW), "VC-16")


@pytest.mark.parametrize("question", ["¿y para el total con Sales?", "y para el total del cierre", "y sobre el total"])
def test_a_for_the_total_that_kept_the_perimeter_is_rejected(question):
    focus = query(step(perimeter=filt("Sub-CG", "LS")))
    kept = query(step(perimeter=filt("Sub-CG", "LS")))
    assert fails(vin(kept, question, focus=focus), "VC-15") == ["rollup_not_widened"]


def test_a_for_the_total_that_widened_the_perimeter_passes():
    focus = query(step(perimeter=filt("Sub-CG", "LS")))
    wide = query(step(perimeter={"op": "all"}))
    assert fails(vin(wide, "¿y para el total con Sales?", focus=focus), "VC-15") == []


@pytest.mark.parametrize("text", ["y para el total con Sales", "¿y en total con el margen?", "y sobre el total del margen"])
def test_the_metric_swap_recogniser_does_not_answer_a_question_that_asks_for_the_total(text):
    # the swap would keep the perimeter and ignore the «total»: the translator (and VC-15) read it whole
    assert recognize_followup(q(text, m_metric("m1", "sales", "Sales")), convo(valor())) is None
