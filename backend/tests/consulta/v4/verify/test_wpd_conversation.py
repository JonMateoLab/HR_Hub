"""WP-D (design 20 RC-5): VC-10b (a touched slot stays coherent) and VC-15 (inherited context). Unit lane: typed plans
and mention types only, no client names, no figures. Each test names the class it closes."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.qpl import ValidationContext, parse_turn_plan
from app.agents.consulta.v4.qpl.patch import apply_patch
from app.agents.consulta.v4.qpl.validate import MentionInfo
from app.agents.consulta.v4.verify import verify
from app.agents.consulta.v4.verify.checks import run_checks, vc10
from app.agents.consulta.v4.verify.conversation import refers_back, self_contained
from tests.consulta.v4.state.helpers import ranking_by_client
from tests.consulta.v4.verify._fakes import Env, StepRes, codes, query, rev_fact, step

OTHER = {"op": "filter", "dim": "Sub-CG", "values": ["LS"]}


def mi(*types):
    return {f"m{i}": MentionInfo(f"m{i}", t, None, label=t) for i, t in enumerate(types, 1)}


def narrow_focus():
    return ranking_by_client()  # perimeter: one Sub-CG


def all_close(**kw):
    return query(step(perimeter={"op": "all"}, **kw))


def env(plan, *types, focus=None, patch=None, question="", **kw):
    ctx = ValidationContext(level="bound", focus=focus, mentions=mi(*types))
    return Env(plan=plan, ctx=ctx, patch=patch, **kw)


def vin(e, question, prior_turns=1):
    i = e.input()
    return type(i)(**{**i.__dict__, "question": question, "prior_turns": prior_turns})


def findings(e, question, check, prior_turns=1):
    return [f for f in run_checks(vin(e, question, prior_turns)) if f.check == check]


# ---------------------------------------------------------------- the cues are the reader's
@pytest.mark.parametrize(
    "q,types,back",
    [
        ("¿Y su Sales?", ("metric",), True),  # connector + possessive
        ("¿Cuál de esos tiene mejor margen?", ("filler", "anaphora", "metric"), True),  # reader anaphora
        ("¿Y cuánto suman los negativos?", ("filler",), True),
        ("cuales?", ("filler",), True),
        ("¿quién tira más para abajo?", (), True),  # ellipsis: short, the reader found nothing of its own
        ("cuanto vendimos en septiembre?", ("time",), False),  # a period of its own: not an ellipsis
        ("¿qué sub-cg mejora más respecto a su plan?", ("axis", "vs_cue"), False),  # «su» is not a back cue
        ("¿Cuántos clientes tienen CCI negativo?", ("output_cue", "metric"), False),
        ("Ordena los siete bloques por desviación de revenue contra plan.", ("metric",), False),
        ("¿Qué margen tiene el total de SPP?", ("metric", "set"), False),
    ],
)
def test_refers_back_reuses_the_reader_cues(q, types, back):
    assert refers_back(vin(env(all_close(), *types), q)) is back


# ---------------------------------------------------------------- VC-15 / D-2: a fresh question that drops the inherited perimeter
def test_self_contained_question_that_drops_the_perimeter_is_answered_with_a_note():
    q = "¿Cuántos clientes tienen CCI negativo?"
    e = env(all_close(), "output_cue", "metric", focus=narrow_focus())
    i = vin(e, q)
    assert self_contained(i) and codes(vc10(i)) == []
    note = [f for f in run_checks(i) if f.check == "VC-15" and f.kind == "annotate"]
    assert [f.code for f in note] == ["inherited_perimeter_dropped"] and note[0].caveat
    assert not [f for f in run_checks(i) if f.kind == "fail" and f.check in ("VC-10", "VC-15")]


def test_a_note_makes_the_verdict_verified_with_assumption():
    e = env(all_close(), "metric", focus=narrow_focus())
    verdict = verify(vin(e, "¿Cuál es el Revenue del cierre en septiembre?"))
    assert verdict.outcome == "verified_with_assumption" and verdict.caveats_to_add


def test_a_question_that_refers_back_and_drops_the_perimeter_is_rejected_not_annotated():
    e = env(all_close(), "metric", focus=narrow_focus())
    i = vin(e, "¿Y su Revenue de este mes?")
    assert codes(vc10(i)) == ["perimeter_widened"]
    assert not [f for f in findings(e, "¿Y su Revenue de este mes?", "VC-15") if f.kind == "annotate"]


def test_the_wv1_widening_without_a_question_is_still_rejected():
    e = env(all_close(), "output", focus=narrow_focus())
    assert codes(vc10(e.input())) == ["perimeter_widened"]


# ---------------------------------------------------------------- VC-15: a patch that swapped the perimeter for the whole close
def _perimeter_patch():
    return parse_turn_plan({"type": "patch", "ops": [{"op": "set_perimeter", "perimeter": {"op": "all"}}]})


def test_patch_widening_the_perimeter_without_a_word_is_rejected():
    focus = narrow_focus()
    patch = _perimeter_patch()
    e = env(apply_patch(focus, patch), focus=focus, patch=patch)
    assert codes(findings(e, "¿Y el mejor?", "VC-15")) == ["perimeter_widened_by_patch"]


@pytest.mark.parametrize(
    "q,types",
    [("¿Y en total, con todos los clusters?", ()), ("¿Y el total SPP?", ("set",)), ("¿Y sin filtros?", ())],
)
def test_patch_widening_the_perimeter_on_purpose_is_kept(q, types):
    focus = narrow_focus()
    patch = _perimeter_patch()
    e = env(apply_patch(focus, patch), *types, focus=focus, patch=patch)
    assert codes(findings(e, q, "VC-15")) == []


# ---------------------------------------------------------------- VC-15: «todo su bloque» / «en total» that left the perimeter alone
def _regroup_patch():
    return parse_turn_plan(
        {
            "type": "patch",
            "ops": [{"op": "set_group_by", "group_by": []}, {"op": "set_output", "output": "valor"}],
        }
    )


def test_rollup_that_kept_the_perimeter_is_rejected():
    """«En todo SPP» / «todo su bloque» name a level above: the same perimeter is not it (WP-G item 5)."""
    focus = narrow_focus()
    patch = _regroup_patch()
    e = env(apply_patch(focus, patch), focus=focus, patch=patch)
    for q in ("¿Y en total de SPP?", "¿Y en todo SPP?", "¿Y todo su bloque?", "¿Y a nivel global?"):
        assert codes(findings(e, q, "VC-15")) == ["rollup_not_widened"], q


def test_bare_total_after_a_breakdown_inside_a_narrowed_perimeter_is_that_perimeters_total():
    """WP-G item 5: «¿y en total?» after a list of clients of a Sub-CG is the Sub-CG's total, said as such."""
    focus = narrow_focus()
    patch = _regroup_patch()
    e = env(apply_patch(focus, patch), focus=focus, patch=patch)
    for q in ("¿Y en total?", "¿y en conjunto?"):
        fs = findings(e, q, "VC-15")
        assert codes(fs) == [] and [f.code for f in fs] == ["rollup_of_the_perimeter"] and fs[0].caveat, q


def test_bare_total_over_a_single_figure_still_must_climb():
    focus = query(step(perimeter={"op": "filter", "dim": "Sub-CG", "values": ["LS"]}))
    patch = parse_turn_plan({"type": "patch", "ops": [{"op": "set_output", "output": "valor"}]})
    e = env(apply_patch(focus, patch), focus=focus, patch=patch)
    assert codes(findings(e, "¿Y en total?", "VC-15")) == ["rollup_not_widened"]


def test_rollup_that_widened_the_perimeter_passes():
    focus = narrow_focus()
    patch = _regroup_patch()
    plan = apply_patch(focus, patch)
    wide = plan.model_copy(update={"steps": (plan.steps[0].model_copy(update={"perimeter": {"op": "all"}}),)})
    assert codes(findings(env(wide, focus=focus, patch=patch), "¿Y en total?", "VC-15")) == []


def test_no_rollup_word_no_rollup_finding():
    focus = narrow_focus()
    patch = _regroup_patch()
    e = env(apply_patch(focus, patch), focus=focus, patch=patch)
    assert codes(findings(e, "¿Y cuánto es?", "VC-15")) == []


# ---------------------------------------------------------------- VC-15: a back-reference with nothing to refer to
def test_possessive_follow_up_with_no_focus_is_not_answered_over_the_whole_close():
    e = env(all_close(), "metric")
    assert codes(findings(e, "¿Y su Sales?", "VC-15")) == ["back_reference_unresolved"]


@pytest.mark.parametrize(
    "q,types",
    [
        ("Ordena los siete bloques por desviación de revenue contra plan.", ("metric",)),  # a first question
        ("¿Y el total SPP?", ("set",)),  # names the whole close
        ("¿Cuál es el Revenue del cierre?", ("metric",)),
    ],
)
def test_first_questions_and_named_perimeters_are_not_back_references(q, types):
    assert codes(findings(env(all_close(), *types), q, "VC-15")) == []


def test_a_first_message_has_nothing_to_refer_to():
    e = env(all_close(), "metric")
    assert codes(findings(e, "¿Y su Sales?", "VC-15", prior_turns=0)) == []


def test_whole_close_focus_makes_a_follow_up_without_perimeter_fine():
    focus = all_close()
    e = env(all_close(), "metric", focus=focus)
    assert codes(findings(e, "¿Y su Sales?", "VC-15")) == []


# ---------------------------------------------------------------- VC-10b: a touched slot stays coherent
def _focus_with_condition():
    return query(
        step(
            output="ranking",
            measures=[{"key": "Revenue", "vs": {"base": "plan", "form": "abs"}}],
            perimeter=OTHER,
            group_by=[{"kind": "dim", "name": "Master Client Level 1 Name"}],
            condition={
                "op": "cmp",
                "measure": {"key": "Revenue", "vs": {"base": "plan", "form": "abs"}},
                "cmp": "<",
                "threshold": {"value": 0.0},
            },
        )
    )


def test_a_condition_that_became_a_test_on_the_total_is_rejected():
    focus = _focus_with_condition()
    patch = _regroup_patch()
    executed = apply_patch(focus, patch)
    assert executed.steps[0].condition is not None and executed.steps[0].output == "valor"
    e = env(executed, focus=focus, patch=patch)
    assert "condition_on_aggregate" in codes(vc10(e.input()))


def test_a_condition_on_a_ranking_is_fine():
    focus = ranking_by_client()
    patch = parse_turn_plan(
        {
            "type": "patch",
            "ops": [
                {
                    "op": "add_condition",
                    "condition": {
                        "op": "cmp",
                        "measure": {"key": "Revenue"},
                        "cmp": ">",
                        "threshold": {"value": 0.0},
                    },
                }
            ],
        }
    )
    e = env(apply_patch(focus, patch), focus=focus, patch=patch)
    assert codes(vc10(e.input())) == []


def test_a_condition_on_a_measure_the_answer_does_not_show_is_rejected():
    focus = ranking_by_client()
    patch = parse_turn_plan(
        {
            "type": "patch",
            "ops": [
                {
                    "op": "add_condition",
                    "condition": {
                        "op": "cmp",
                        "measure": {"key": "Missing Revenues"},
                        "cmp": ">",
                        "threshold": {"value": 0.0},
                    },
                }
            ],
        }
    )
    e = env(apply_patch(focus, patch), focus=focus, patch=patch)
    assert codes(vc10(e.input())) == ["condition_measure_not_shown"]


def test_a_grouping_that_returns_one_group_of_another_family_is_annotated_not_rejected():
    focus = ranking_by_client()
    patch = parse_turn_plan(
        {
            "type": "patch",
            "ops": [{"op": "set_group_by", "group_by": [{"kind": "set", "name": "responsable_block"}]}],
        }
    )
    executed = apply_patch(focus, patch)
    one = (StepRes(facts=(rev_fact(),), output="ranking", rows_total=1),)
    fs = vc10(env(executed, focus=focus, patch=patch, steps=one).input())
    assert codes(fs) == [] and [f.code for f in fs if f.kind == "annotate"] == ["group_axis_degenerate"]
    many = (StepRes(facts=(rev_fact(),), output="ranking", rows_total=4),)
    assert vc10(env(executed, focus=focus, patch=patch, steps=many).input()) == []


def test_an_answer_that_declares_its_own_assumption_is_not_a_silent_back_reference():
    e = env(all_close(), doc={"assumptions": ("Asumo el resumen del cierre.",)})
    assert codes(findings(e, "da igual", "VC-15")) == []
    assert codes(findings(env(all_close()), "da igual", "VC-15")) == ["back_reference_unresolved"]


def test_a_sum_after_a_list_that_is_not_over_the_rows_shown_is_rejected():
    """Production 2026-11-03: «¿cuánto suman?» after a 5-client list answered the perimeter's total, verified."""
    focus = narrow_focus()
    fresh = query(
        step(perimeter=OTHER)
    )  # a new query over the perimeter, not a patch focused on the rows shown
    e = env(fresh, "filler", focus=focus)
    assert "sum_not_over_shown_rows" in [f.code for f in findings(e, "¿cuánto suman?", "VC-15")]
    assert not [
        f for f in findings(e, "¿cuánto Revenue tiene LS?", "VC-15") if f.code == "sum_not_over_shown_rows"
    ]
