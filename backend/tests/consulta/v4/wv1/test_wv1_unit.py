"""Wrong-verified round 1 (TRIAGE-wv): the classes of error behind the design-half turns that v3 answered wrong AND
marked verified. UNIT lane (synthetic lexicon, no client names, no figures); the real-load turns are in test_wv1_data.py.

Each test names the class it closes, not the question that showed it."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.ingress.normalize import normalize
from app.agents.consulta.v4.qpl import ValidationContext, load_catalog, parse_turn_plan, validate
from app.agents.consulta.v4.qpl.bind import validation_context
from app.agents.consulta.v4.qpl.patch import apply_patch
from app.agents.consulta.v4.resolve.mentions import resolve
from app.agents.consulta.v4.state.patches import is_bare_follow_up
from app.agents.consulta.v4.verify.checks import vc03
from tests.consulta.v4.state.helpers import CLIENT, ranking_by_client
from tests.consulta.v4.verify._fakes import Env, codes, query, step

CAT = load_catalog()


def table(lexicon, q):
    return resolve(normalize(q, lexicon), lexicon)


def outputs(t):
    return [m.first.binding.key for m in t.mentions if m.type == "output_cue"]


# ---------------------------------------------------------------- «cuántos k$ de X» asks for an AMOUNT, not a count
@pytest.mark.parametrize(
    "q",
    [
        "cuantos k$ de revenue tiene LS?",
        "¿Cuántos k€ de Restated hay en LS?",
        "cuantos euros de revenue son de LS",
        "cuantos dolares de sales tiene LS",
        "cuantos miles de k$ de revenue tiene LS",
    ],
)
def test_a_how_many_followed_by_a_money_unit_is_no_count_cue(lexicon, q):
    assert "conteo" not in outputs(table(lexicon, q))


@pytest.mark.parametrize(
    "q",
    [
        "cuantos clientes de LS tienen revenue",
        "cuantos clientes tienen mas de 100 k$ de revenue",
        "cuantos sub-cg hay",
    ],
)
def test_a_how_many_of_things_stays_a_count_cue(lexicon, q):
    assert "conteo" in outputs(table(lexicon, q))


# ---------------------------------------------------------------- «cuántas filas…» cannot be answered by counting clients
def _count_of_clients_plan():
    return {
        "type": "query",
        "steps": [
            {
                "id": "s1",
                "output": "conteo",
                "measures": [{"key": "Missing Revenues"}],
                "population": {"kind": "dim", "name": CLIENT},
                "condition": {
                    "op": "cmp",
                    "measure": {"key": "Missing Revenues"},
                    "cmp": "!=",
                    "threshold": {"value": 0.0},
                },
            }
        ],
    }


def test_counting_rows_is_never_answered_by_counting_clients(lexicon):
    t = table(lexicon, "en cuantas filas se compone el missing rev?")
    ctx = validation_context(t)
    assert ctx.rows_asked
    plan = _count_of_clients_plan()
    plan["steps"][0]["condition"] = None
    errs = validate(plan, CAT, ctx)
    assert [e.code for e in errs] == ["QV-13"] and "filas" in errs[0].message_es


@pytest.mark.parametrize(
    "q", ["cuantos clientes tienen missing rev", "cuantos clientes de LS tienen alertas"]
)
def test_a_count_of_clients_is_untouched_when_rows_are_not_asked(lexicon, q):
    t = table(lexicon, q)
    assert not validation_context(t).rows_asked
    plan = _count_of_clients_plan()
    plan["steps"][0]["condition"] = None
    assert all(e.code != "QV-13" for e in validate(plan, CAT, validation_context(t)))


# ---------------------------------------------------------------- a ranking is ordered by what it SHOWS
def test_set_measures_on_a_ranking_re_points_the_order_to_the_new_measure():
    out = apply_patch(
        ranking_by_client(),
        parse_turn_plan(
            {"type": "patch", "ops": [{"op": "set_measures", "measures": [{"key": "Missing Revenues"}]}]}
        ),
    )
    st = out.steps[0]
    assert [m.key for m in st.measures] == ["Missing Revenues"]
    assert st.order.by.key == "Missing Revenues" and st.order.by.vs is None
    assert (
        st.order.dir == "desc"
    )  # a level reads «mayor primero»; only a variation reads «peor primero» (design §6.3)


def test_set_measures_keeps_the_order_when_the_ordering_measure_is_still_shown():
    out = apply_patch(
        ranking_by_client(),
        parse_turn_plan(
            {
                "type": "patch",
                "ops": [
                    {
                        "op": "set_measures",
                        "measures": [
                            {"key": "Revenue"},
                            {"key": "Revenue", "vs": {"base": "plan", "form": "abs"}},
                            {"key": "Sales"},
                        ],
                    }
                ],
            }
        ),
    )
    assert out.steps[0].order == ranking_by_client().steps[0].order


def test_set_measures_to_another_variation_keeps_the_worst_first_direction():
    out = apply_patch(
        ranking_by_client(),
        parse_turn_plan(
            {
                "type": "patch",
                "ops": [
                    {
                        "op": "set_measures",
                        "measures": [{"key": "Sales", "vs": {"base": "plan", "form": "abs"}}],
                    }
                ],
            }
        ),
    )
    st = out.steps[0]
    assert st.order.by.key == "Sales" and st.order.by.vs.base == "plan" and st.order.dir == "asc"


def test_vc03_rejects_a_ranking_ordered_by_a_measure_it_does_not_show():
    plan = query(
        step(
            output="ranking",
            measures=[{"key": "Missing Revenues"}],
            group_by=[{"kind": "dim", "name": CLIENT}],
            order={"by": {"key": "Revenue", "vs": {"base": "plan", "form": "abs"}}, "dir": "asc"},
            limit=5,
        )
    )
    assert codes(vc03(Env(plan=plan).input())) == ["order_measure_not_shown"]


def test_vc03_accepts_a_ranking_ordered_by_what_it_shows():
    plan = query(
        step(
            output="ranking",
            measures=[{"key": "Revenue"}, {"key": "Revenue", "vs": {"base": "plan", "form": "abs"}}],
            group_by=[{"kind": "dim", "name": CLIENT}],
            order={"by": {"key": "Revenue", "vs": {"base": "plan", "form": "abs"}}, "dir": "asc"},
            limit=5,
        )
    )
    assert vc03(Env(plan=plan).input()) == []
    level_only = query(
        step(
            output="ranking",
            measures=[{"key": "Revenue"}],
            group_by=[{"kind": "dim", "name": CLIENT}],
            order={"by": {"key": "Revenue", "vs": {"base": "plan", "form": "abs"}}, "dir": "asc"},
        )
    )
    assert (
        vc03(Env(plan=level_only).input()) == []
    )  # same measure, another form: the headline says how it is ordered


# ---------------------------------------------------------------- an operation on a result that does not exist
@pytest.mark.parametrize(
    "q",
    [
        "suma?",
        "¿y la suma?",
        "el total",
        "¿cuánto suman?",
        "y el promedio",
        "sumalos",
        "cuales?",
        "¿quiénes?",
        "y cuantos",
        "cuáles son",
    ],
)
def test_an_arithmetic_follow_up_as_the_first_turn_is_asked_about(q):
    assert is_bare_follow_up(q)


@pytest.mark.parametrize(
    "q",
    [
        "suma de Revenue de LS",
        "total spp",
        "da igual",
        "Revenue de LS",
        "cómo vamos",
        "cuales son los clientes de LS",
        "quien lleva el bloque JMP",
    ],
)
def test_a_question_that_names_its_subject_is_no_bare_follow_up(q):
    assert not is_bare_follow_up(q)


def test_replace_measure_from_a_variation_to_a_level_reads_biggest_first():
    out = apply_patch(
        ranking_by_client(),
        parse_turn_plan(
            {"type": "patch", "ops": [{"op": "replace_measure", "new": {"key": "Missing Revenues"}}]}
        ),
    )
    st = out.steps[0]
    assert st.order.by.key == "Missing Revenues" and st.order.by.vs is None and st.order.dir == "desc"


def test_replace_measure_between_variations_keeps_the_direction():
    out = apply_patch(
        ranking_by_client(),
        parse_turn_plan({"type": "patch", "ops": [{"op": "replace_measure", "new": {"key": "Sales"}}]}),
    )
    assert (
        out.steps[0].order.by.key == "Sales"
        and out.steps[0].order.by.vs is not None
        and out.steps[0].order.dir == "asc"
    )


def test_vc10_a_measure_swap_may_re_point_the_order_of_a_ranking():
    from app.agents.consulta.v4.verify.checks import vc10

    focus = ranking_by_client()
    patch = parse_turn_plan(
        {"type": "patch", "ops": [{"op": "replace_measure", "new": {"key": "Missing Revenues"}}]}
    )
    executed = apply_patch(focus, patch)
    env = Env(plan=executed, ctx=ValidationContext(level="bound", focus=focus), patch=patch)
    assert vc10(env.input()) == []
    cheat = executed.model_copy(update={"steps": (executed.steps[0].model_copy(update={"limit": 3}),)})
    assert codes(
        vc10(Env(plan=cheat, ctx=ValidationContext(level="bound", focus=focus), patch=patch).input())
    ) == ["slot_changed"]


# ---------------------------------------------------------------- an elliptical follow-up answered over a wider perimeter than the conversation's
def _focus_in_one_sub_cg():
    return ranking_by_client()  # perimeter: one Sub-CG


def _mi(*types):
    from app.agents.consulta.v4.qpl.validate import MentionInfo

    return {f"m{i}": MentionInfo(f"m{i}", t, None, label=t) for i, t in enumerate(types, 1)}


def test_vc10_a_new_query_without_perimeter_after_a_narrow_focus_is_rejected():
    plan = query(
        step(output="ranking", group_by=[{"kind": "dim", "name": "Sub-CG"}], perimeter={"op": "all"})
    )
    ctx = ValidationContext(level="bound", focus=_focus_in_one_sub_cg(), mentions=_mi("output"))
    from app.agents.consulta.v4.verify.checks import vc10

    assert codes(vc10(Env(plan=plan, ctx=ctx).input())) == ["perimeter_widened"]


@pytest.mark.parametrize(
    "mentions,perimeter",
    [
        (_mi("set"), {"op": "all"}),  # «todo SPP»: the user widened it on purpose
        (_mi("client"), {"op": "filter", "dim": "Sub-CG", "values": ["CGS"]}),  # a named client / Sub-CG
        (
            _mi("output"),
            {"op": "filter", "dim": "Sub-CG", "values": ["LS"]},
        ),  # the focus perimeter carried over
    ],
)
def test_vc10_a_perimeter_the_user_named_or_the_focus_kept_is_fine(mentions, perimeter):
    from app.agents.consulta.v4.verify.checks import vc10

    plan = query(step(output="ranking", group_by=[{"kind": "dim", "name": "Sub-CG"}], perimeter=perimeter))
    ctx = ValidationContext(
        level="bound",
        focus=_focus_in_one_sub_cg(),
        mentions=mentions,
        provenance=frozenset({"filter:Sub-CG=LS", "filter:Sub-CG=CGS"}),
    )
    assert vc10(Env(plan=plan, ctx=ctx).input()) == []


def test_vc10_the_first_turn_of_a_conversation_has_nothing_to_widen():
    from app.agents.consulta.v4.verify.checks import vc10

    plan = query(
        step(output="ranking", group_by=[{"kind": "dim", "name": "Sub-CG"}], perimeter={"op": "all"})
    )
    assert vc10(Env(plan=plan, ctx=ValidationContext(level="bound", mentions=_mi("output"))).input()) == []


def test_vc10_a_meta_or_honest_no_answer_in_a_conversation_widens_nothing():
    from app.agents.consulta.v4.verify.checks import vc10

    plan = query(
        step(
            output="sin_fuente",
            measures=[],
            no_source={"reason": "topic", "topic": "forecast"},
            perimeter={"op": "all"},
        )
    )
    ctx = ValidationContext(level="bound", focus=_focus_in_one_sub_cg(), mentions=_mi("no_source"))
    assert vc10(Env(plan=plan, ctx=ctx).input()) == []
