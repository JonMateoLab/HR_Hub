"""VC-16 (trait 2): a follow-up that NAMES a metric keeps what the previous answer had (perimeter, comparison base and form)
unless the user changes it, and carries the metric it asked for. Unit lane: typed plans and mention types, no figures."""

from __future__ import annotations

from app.agents.consulta.v4.qpl import ValidationContext, parse_turn_plan
from app.agents.consulta.v4.qpl.validate import MentionInfo
from app.agents.consulta.v4.verify import CHECKS, status_by_check
from app.agents.consulta.v4.verify.checks import run_checks
from tests.consulta.v4.state.helpers import bound, filt
from tests.consulta.v4.verify._fakes import Env, query, step

PLAN_PCT = {"base": "plan", "form": "pct"}
PLAN_ABS = {"base": "plan", "form": "abs"}
LS = filt("Sub-CG", "LS")
CLIENT_X = filt("Master Client Level 1 Name", "X")


def mentions(*pairs):
    """(type, value) pairs as the reader's table: a metric mention carries the measure key it resolves to."""
    return {f"m{i}": MentionInfo(f"m{i}", t, v, label=v or t) for i, (t, v) in enumerate(pairs, 1)}


def focus_sales(vs=PLAN_PCT, perimeter=LS):
    return bound("valor", measures=[{"key": "Sales", "vs": vs}], perimeter=perimeter)


def vin(plan, question, *pairs, focus=None, patch=None, prior_turns=1):
    ctx = ValidationContext(level="bound", focus=focus, mentions=mentions(*pairs))
    i = Env(plan=plan, ctx=ctx, patch=patch).input()
    return type(i)(**{**i.__dict__, "question": question, "prior_turns": prior_turns})


def vc16(i):
    return [f for f in run_checks(i) if f.check == "VC-16"]


def answer(measure, perimeter=LS):
    return query(step(measures=[measure], perimeter=perimeter))


Q = ("¿Y en Revenue?", ("metric", "Revenue"))


def test_the_check_is_registered_as_the_sixteenth_and_hard():
    assert list(CHECKS)[-2] == "VC-16" and CHECKS["VC-16"][0] == "hard"  # VC-17 follows it (golden G09)


# ---------------------------------------------------------------- the metric asked for is in the answer
def test_a_follow_up_that_names_sales_but_answers_revenue_is_rejected():
    i = vin(
        answer({"key": "Revenue", "vs": PLAN_PCT}), "¿Y sus Sales?", ("metric", "Sales"), focus=focus_sales()
    )
    assert [f.code for f in vc16(i) if f.kind == "fail"] == ["follow_up_metric_missing"]


# ---------------------------------------------------------------- the comparison and its form are kept
def test_k71_the_comparison_dropped_by_a_fresh_query_is_rejected():
    i = vin(answer({"key": "Revenue"}), *Q, focus=focus_sales())
    assert [f.code for f in vc16(i) if f.kind == "fail"] == ["follow_up_vs_dropped"]


def test_k71_the_form_dropped_by_a_fresh_query_is_rejected():
    i = vin(answer({"key": "Revenue", "vs": PLAN_ABS}), *Q, focus=focus_sales())
    assert [f.code for f in vc16(i) if f.kind == "fail"] == ["follow_up_form_dropped"]


def test_another_base_is_a_change_nobody_asked_for():
    i = vin(answer({"key": "Revenue", "vs": {"base": "lfy", "form": "pct"}}), *Q, focus=focus_sales())
    assert [f.code for f in vc16(i) if f.kind == "fail"] == ["follow_up_vs_changed"]


def test_the_same_comparison_and_form_is_clean():
    i = vin(answer({"key": "Revenue", "vs": PLAN_PCT}), *Q, focus=focus_sales())
    assert vc16(i) == []


def test_k67_a_metric_with_no_plan_is_shown_without_it_and_the_answer_says_so():
    i = vin(answer({"key": "Current FY Backlog"}), "¿Y el backlog del año en curso?",
            ("metric", "Current FY Backlog"), focus=focus_sales())  # fmt: skip
    f = vc16(i)
    assert [(x.kind, x.code) for x in f] == [("annotate", "follow_up_vs_unavailable")] and "plan" in f[
        0
    ].caveat
    assert status_by_check(run_checks(i))["VC-16"] == "annotated"  # an annotation never blocks


def test_the_user_who_names_the_comparison_changes_it_on_purpose():
    i = vin(answer({"key": "Revenue"}), "¿Y en Revenue sin plan?", ("metric", "Revenue"), ("vs_cue", "plan"),
            focus=focus_sales())  # fmt: skip
    assert vc16(i) == []


def test_a_patch_that_sets_the_comparison_is_the_users_explicit_change():
    p = parse_turn_plan({"type": "patch", "ops": [{"op": "set_vs", "vs": PLAN_ABS}]})
    i = vin(answer({"key": "Revenue", "vs": PLAN_ABS}), *Q, focus=focus_sales(), patch=p)
    assert vc16(i) == []


# ---------------------------------------------------------------- the perimeter is kept
def test_k60_a_partly_dropped_perimeter_is_rejected():
    both = {"op": "intersect", "args": [LS, CLIENT_X]}
    i = vin(answer({"key": "CCI%"}, perimeter=LS), "¿Y el margen?", ("metric", "CCI%"),
            focus=bound("valor", measures=[{"key": "Revenue"}], perimeter=both))  # fmt: skip
    assert [f.code for f in vc16(i) if f.kind == "fail"] == ["follow_up_perimeter_dropped"]


def test_a_perimeter_named_in_the_question_is_the_users_change():
    i = vin(answer({"key": "CCI%"}, perimeter=CLIENT_X), "¿Y el margen de X?", ("metric", "CCI%"),
            ("client", "X"), focus=bound("valor", measures=[{"key": "Revenue"}], perimeter=LS))  # fmt: skip
    assert vc16(i) == []


def test_the_whole_close_asked_for_with_a_word_is_not_a_drop():
    i = vin(answer({"key": "CCI%"}, perimeter={"op": "all"}), "¿Y el margen en total?", ("metric", "CCI%"),
            focus=bound("valor", measures=[{"key": "Revenue"}], perimeter=LS))  # fmt: skip
    assert vc16(i) == []


# ---------------------------------------------------------------- not a follow-up: not this check's business
def test_a_question_that_stands_alone_is_a_new_topic():
    i = vin(answer({"key": "Revenue"}), "Revenue de todo el cierre en septiembre", ("metric", "Revenue"),
            ("time", None), focus=focus_sales())  # fmt: skip
    assert vc16(i) == []


def test_a_first_message_has_nothing_to_keep():
    i = vin(answer({"key": "Revenue"}), *Q, focus=None, prior_turns=0)
    assert vc16(i) == []
