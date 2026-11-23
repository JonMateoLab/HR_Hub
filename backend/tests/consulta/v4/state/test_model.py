"""ConversationState (design §6.1, §6.2, §6.5): transitions, persistence, caps."""

from __future__ import annotations

import json

import pytest

from app.agents.consulta.v4.qpl import parse_turn_plan
from app.agents.consulta.v4.qpl.schema import Patch, ReplaceMeasure, SetGroupBy, SwapMention
from app.agents.consulta.v4.state.model import (
    MAX_RESULTS,
    MAX_STACK,
    ConversationState,
    PendingClarification,
    ShownResult,
    is_correction,
    match_pending,
)
from tests.consulta.v4.state.helpers import (
    CLIENT,
    REV,
    REV_PLAN_ABS,
    bound,
    convo,
    filt,
    shown,
    state_with_ranking,
)


def valor(dim_value="LS"):
    return bound("valor", measures=[REV, REV_PLAN_ABS], perimeter=filt("Sub-CG", dim_value))


def meta():
    return parse_turn_plan(
        {"type": "query", "steps": [{"id": "s1", "output": "meta", "meta": {"source": "alerts"}}]}
    )


def test_a_data_query_pushes_the_old_focus_and_takes_over():
    s0 = ConversationState.new("L1")
    s1 = s0.after_data(valor("LS"))
    s2 = s1.after_data(valor("AG"))
    assert s0.turn_seq == 0 and s1.turn_seq == 1 and s2.turn_seq == 2
    assert s1.focus.turn_seq == 1 and s1.stack == ()
    assert s2.focus.query == valor("AG") or s2.focus.query.steps[0].perimeter.values == ("AG",)
    assert [f.turn_seq for f in s2.stack] == [1]


def test_meta_does_not_displace_the_data_focus():
    s = convo(valor()).after_meta(meta())
    assert s.focus.kind == "data" and s.meta_focus.kind == "meta" and s.stack == ()
    assert s.turn_seq == 2
    # «¿y qué alertas tiene?» then «¿y el B2B?» goes back to the data (§6.2): the data focus is untouched
    assert s.focus.turn_seq == 1


def test_clarify_sets_pending_and_any_other_turn_clears_it():
    opt = valor()
    p = PendingClarification(slot="metric", options=(("revenue", opt),))
    s = convo(valor()).after_clarify(p)
    assert s.pending == p and s.turn_seq == 2 and s.focus.turn_seq == 1
    assert s.after_data(valor("AG")).pending is None
    assert s.after_refusal().pending is None


def test_stack_and_results_are_capped():
    s = ConversationState.new("L1")
    for i in range(12):
        s = s.after_data(valor("LS"), shown=[shown(i + 1, ["A"])])
    assert len(s.stack) == MAX_STACK == 8
    assert len(s.results) == MAX_RESULTS == 8


def test_shown_rows_are_capped_at_fifty():
    with pytest.raises(ValueError):
        shown(1, [f"c{i}" for i in range(51)])
    assert len(shown(1, [f"c{i}" for i in range(50)]).rows) == 50


def test_correction_replaces_the_focus_and_pushes_nothing():
    s = convo(valor("LS"), valor("AG"))
    assert len(s.stack) == 1
    patch = Patch(ops=(ReplaceMeasure(old="Revenue", new={"key": "Sales"}),))
    assert is_correction(patch)
    fixed = parse_turn_plan(
        {"type": "query", "steps": [{"id": "s1", "output": "valor", "measures": [{"key": "Sales"}],
                                     "perimeter": filt("Sub-CG", "AG")}]}
    )  # fmt: skip
    s2 = s.after_patch(patch, fixed)
    assert len(s2.stack) == 1 and s2.stack[0] == s.stack[0]  # not a new topic
    assert s2.focus.query.steps[0].measures[0].key == "Sales"


def test_a_plain_patch_is_a_new_step_of_the_topic():
    s = convo(valor("LS"))
    patch = Patch(ops=(SetGroupBy(group_by=({"kind": "dim", "name": CLIENT},)),))
    assert not is_correction(patch)
    s2 = s.after_patch(patch, valor("LS"))
    assert len(s2.stack) == 1 and s2.focus.turn_seq == 2


@pytest.mark.parametrize(
    "ops, expected",
    [
        ((ReplaceMeasure(old="Revenue", new={"key": "Sales"}),), True),
        ((ReplaceMeasure(new={"key": "Sales"}),), False),  # «¿y el B2B?»: no `old`
        ((SwapMention(new="m1", reading="r2"),), True),
        ((SwapMention(new="m1"),), False),  # «¿y JMP?»
    ],
)
def test_is_correction(ops, expected):
    assert is_correction(Patch(ops=ops)) is expected
    assert is_correction(Patch(pop=1, ops=ops)) is False


def test_going_back_twice_alternates_between_the_last_two_topics():
    a, b = valor("LS"), valor("AG")
    s = convo(a, b)  # focus b, stack [a]
    back = Patch(pop=1, ops=(SetGroupBy(group_by=()),))
    s2 = s.after_patch(back, a)  # back to a: b is pushed, a leaves the stack
    assert [f.query.steps[0].perimeter.values for f in s2.stack] == [("AG",)]
    s3 = s2.after_patch(back, b)  # and again: alternate
    assert [f.query.steps[0].perimeter.values for f in s3.stack] == [("LS",)]
    assert s3.focus.query.steps[0].perimeter.values == ("AG",)


def test_a_patch_without_a_focus_is_refused():
    with pytest.raises(ValueError):
        ConversationState.new("L1").after_patch(Patch(ops=(SetGroupBy(group_by=()),)), valor())


def test_focus_for_pop():
    s = convo(valor("LS"), valor("AG"), valor("JMP"))
    assert s.focus_for(0) is s.focus
    assert s.focus_for(1).turn_seq == 2 and s.focus_for(2).turn_seq == 1 and s.focus_for(3) is None


def test_result_infos_are_relative_to_the_turn_being_answered():
    s = state_with_ranking(rows=("A", "B", "C"))
    (info,) = s.result_infos()
    assert (
        info.turn == -1 and info.n_rows == 3 and info.row_labels == ("A", "B", "C") and info.load_id == "L1"
    )
    s2 = s.after_meta(meta())
    assert s2.result_infos()[0].turn == -2


def test_entities_lists_what_the_conversation_was_about_most_recent_first():
    s = convo(valor("LS"), valor("AG"))
    assert s.entities() == ("AG", "LS")


# ---------------------------------------------------------------- persistence (§6.5)
def test_json_round_trip_is_lossless_and_json_safe():
    s = (
        state_with_ranking()
        .after_meta(meta())
        .after_clarify(
            PendingClarification(slot="metric", options=(("revenue", valor()), ("margen", valor("AG"))))
        )
    )
    s = s.with_lens_context({"lens": "cg-lead"})
    payload = s.to_json()
    assert json.loads(json.dumps(payload)) == payload  # what the store writes
    assert ConversationState.from_json(payload) == s
    assert ConversationState.from_json(json.dumps(payload)) == s
    assert ConversationState.from_json(json.dumps(payload).encode()) == s


@pytest.mark.parametrize(
    "raw", [None, "", "{", "[]", "123", {"version": 2, "load_id": "L1"}, {"version": 1}, {"x": 1}]
)
def test_a_missing_corrupt_or_foreign_state_is_no_state(raw):
    assert ConversationState.from_json(raw) is None


def test_unknown_fields_are_rejected_not_silently_dropped():
    payload = convo(valor()).to_json()
    payload["surprise"] = 1
    assert ConversationState.from_json(payload) is None


def test_focus_queries_are_stored_canonical():
    from app.agents.consulta.v4.qpl import canonical

    s = convo(valor())
    assert s.focus.query == canonical(s.focus.query)


# ---------------------------------------------------------------- pending picks (§6.2)
def _pending():
    return ConversationState.new("L1").after_clarify(
        PendingClarification(
            slot="metric",
            options=(("revenue", valor("LS")), ("margen", valor("AG")), ("crecimiento", valor("JMP"))),
        )
    )


@pytest.mark.parametrize(
    "text, idx",
    [
        ("la segunda", 1),
        ("la primera", 0),
        ("opción 3", 2),
        ("el tercero", 2),
        ("por margen", 1),
        ("crecimiento", 2),
    ],
)
def test_match_pending_picks_one_option(text, idx):
    st = _pending()
    assert match_pending(text, st) == st.pending.options[idx][1]


@pytest.mark.parametrize("text", ["no sé", "la sexta", "por margen o por revenue", "la primera y la segunda"])
def test_match_pending_never_guesses(text):
    assert match_pending(text, _pending()) is None


def test_match_pending_without_pending():
    assert match_pending("la segunda", convo(valor())) is None


def test_shown_result_labels_flatten_all_key_parts():
    r = ShownResult(turn_seq=1, step="s1", output="ranking", group_dims=("Sub-CG", CLIENT),
                    rows=(("LS", "X"), ("AG", None)), perimeter={"op": "all"}, load_id="L1")  # fmt: skip
    assert r.labels() == ("LS", "X", "AG")


def test_state_round_trips_through_the_conversation_store(tmp_path):
    """§6.5: `turn.state_json` is written by the store and the next turn gets exactly that state back."""
    from app.consulta.store import SqliteConversationStore

    store = SqliteConversationStore(tmp_path / "c.sqlite")
    c = store.create("alice", "q", None, None)
    s1 = state_with_ranking().after_meta(meta())
    t = store.append_turn(c.id, "alice", "uno")
    store.fill_turn(t.id, "alice", "a", [], [], True, [], engine="v3", plan={"k": 1}, state=s1.to_json())
    back = ConversationState.from_json(store.last_v3_state(c.id, "alice"))
    assert back == s1
    t2 = store.append_turn(c.id, "alice", "dos")
    s2 = back.after_data(valor("AG"))
    store.fill_turn(t2.id, "alice", "b", [], [], True, [], engine="v3", state=s2.to_json())
    assert ConversationState.from_json(store.last_v3_state(c.id, "alice")) == s2


def test_match_pending_ignores_an_option_word_that_points_at_the_focus():
    """C25#2: «vale, su margen entonces» after a refusal left a clarify pending replayed the stored top-5 plan."""
    st = convo(valor("LS")).after_clarify(
        PendingClarification(slot="metric", options=(("revenue", valor("LS")), ("margen", valor("AG"))))
    )
    assert st.focus is not None or st.pending is not None
    st = st.model_copy(update={"focus": convo(valor("LS")).focus})
    assert match_pending("vale, su margen entonces", st) is None
    assert match_pending("por margen", st) == st.pending.options[1][1]
