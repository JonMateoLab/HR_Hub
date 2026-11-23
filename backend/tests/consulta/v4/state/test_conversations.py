"""The multi-turn examples of design §3.4 (C1-C4) as STATE TRANSITIONS from their QPL JSON, with the state going through
`state_json` between turns (what the store does), every applied patch re-validated as a bound plan, and the recogniser
agreeing with the design's own patch wherever the design writes one."""

from __future__ import annotations

import json

from app.agents.consulta.v4.qpl import ValidationContext, load_catalog, parse_turn_plan, validate
from app.agents.consulta.v4.qpl.patch import apply_patch, atom_family, patch_hook
from app.agents.consulta.v4.qpl.schema import Patch
from app.agents.consulta.v4.state.model import ConversationState, PendingClarification
from app.agents.consulta.v4.state.patches import recognize_followup
from tests.consulta.v4.qpl.examples import E
from tests.consulta.v4.state.helpers import (
    CLIENT,
    REV,
    REV_PLAN_ABS,
    atom_of,
    bound,
    filt,
    m_axis,
    m_block,
    m_metric,
    q,
    shown,
)

CAT = load_catalog()
BOUND = ValidationContext(level="bound")


def persist(state: ConversationState) -> ConversationState:
    """What the store does between two turns: JSON text out, JSON text in."""
    back = ConversationState.from_json(json.dumps(state.to_json()))
    assert back == state
    return back


def design(eid) -> Patch:
    return parse_turn_plan(E[eid].plan)


def run_patch(
    state, patch, *, atoms=None, rows=None, dims=(CLIENT,), correction=None, assumptions=None, readings=None
):
    """One patch turn: apply (focus of `pop`), validate (QV-27 hook too), transition, persist."""
    base = state.focus_for(patch.pop)
    ctx = ValidationContext(
        focus=base.query, results=state.result_infos(), load_id=state.load_id,
        apply_patch=patch_hook(state=state, atoms=atoms),
    )  # fmt: skip
    out = apply_patch(base.query, patch, state=state, atoms=atoms)
    assert validate(out, CAT, BOUND) == [], validate(out, CAT, BOUND)
    assert [e for e in validate(patch, CAT, ctx) if e.code == "QV-27"] == []
    sh = [shown(state.turn_seq + 1, rows, dims=dims, perimeter=filt("Sub-CG", "LS"))] if rows else []
    nxt = state.after_patch(
        patch, out, shown=sh, correction=correction, assumptions=assumptions, readings=readings
    )
    return persist(nxt), out


def test_c1_exploration_four_turns():
    # 1. «Revenue de Life Sciences frente al plan»: valor, opens focus F1
    f1 = bound("valor", measures=[REV, REV_PLAN_ABS], perimeter=filt("Sub-CG", "LS"))
    st = persist(ConversationState.new("L1").after_data(f1))
    assert st.focus.turn_seq == 1 and st.stack == ()
    # 2. «¿y por cliente?»: the recogniser emits the design's patch; the metric and perimeter are the focus's (VC-10)
    r = recognize_followup(q("¿y por cliente?", m_axis("m1", "cliente", dim=CLIENT)), st)
    assert r.plan == design("C1.2")
    st, f2 = run_patch(st, r.plan, rows=["A", "B", "C", "D", "E"])
    s2 = f2.steps[0]
    assert (s2.output, s2.limit, s2.perimeter) == ("ranking", 5, f1.steps[0].perimeter)
    assert [f.turn_seq for f in st.stack] == [1] and st.focus.turn_seq == 2
    # 3. «solo los negativos»: the design's patch; the listing now shows only those, so the rows shown are fewer
    r = recognize_followup(q("solo los negativos"), st)
    assert r.plan == design("C1.3")
    st, f3 = run_patch(st, r.plan, rows=["C", "E"])
    assert f3.steps[0].limit is None and f3.steps[0].condition.threshold.unit == "k$"
    # 4. «el segundo, ¿cuánto backlog tiene?»: the second row AS SHOWN IN TURN 3 (E), not turn 2's (B)
    r = recognize_followup(
        q("el segundo, ¿cuánto backlog tiene?", m_metric("m1", "backlog", "Total Backlog")), st
    )
    assert r.plan == design("C1.4")
    st, f4 = run_patch(st, r.plan)
    s4 = f4.steps[0]
    assert s4.output == "valor" and s4.condition is None and s4.group_by == ()
    assert {(a.dim, a.values) for a in s4.perimeter.args} == {("Sub-CG", ("LS",)), (CLIENT, ("E",))}
    assert [m.key for m in s4.measures] == ["Total Backlog"] and st.turn_seq == 4 and len(st.stack) == 3


def block(m):
    return {"op": "set", "name": "responsable_block", "member": m}


def test_c2_subject_change_and_correction():
    f1 = bound("valor", measures=[REV, REV_PLAN_ABS], perimeter=block("NS"))
    st = persist(ConversationState.new("L1").after_data(f1))
    # 2. «¿y JMP?»: only the block atom changes
    r = recognize_followup(q("¿y JMP?", m_block("m1", "JMP", "JMP")), st)
    assert r.plan == design("C2.2")
    st, f2 = run_patch(st, r.plan, atoms={"m1": atom_of(None, block("JMP"), "set:responsable_block")})
    assert f2.steps[0].perimeter.member == "JMP" and f2.steps[0].measures == f1.steps[0].measures
    assert len(st.stack) == 1  # a new step of the topic
    # 3. «no, quería Sales»: replace_measure; the vs is kept; the corrected focus REPLACES the JMP one (no new topic)
    r = recognize_followup(q("no, quería Sales", m_metric("m1", "Sales", "Sales")), st)
    assert r.plan == design("C2.3") and r.correction
    stack_before = st.stack
    st, f3 = run_patch(st, r.plan, correction=r.correction)
    assert st.stack == stack_before and st.focus.turn_seq == 3
    assert [(m.key, m.vs and m.vs.form) for m in f3.steps[0].measures] == [("Sales", None), ("Sales", "abs")]
    assert f3.steps[0].perimeter.member == "JMP"


def test_c3_back_to_what_was_before():
    top = {"op": "set", "name": "top_client"}
    f1 = bound("valor", measures=[REV, REV_PLAN_ABS], perimeter=top)
    st = persist(ConversationState.new("L1").after_data(f1))
    # 2. «¿qué alertas tiene?»: a meta focus whose perimeter is the bound copy of F1's; F1 stays the data focus
    meta = parse_turn_plan(
        {
            "type": "query",
            "steps": [{"id": "s1", "output": "meta", "meta": {"source": "alerts"}, "perimeter": top}],
        }
    )
    st = persist(st.after_meta(meta))
    assert st.focus.turn_seq == 1 and st.stack == ()
    assert st.meta_focus.query.steps[0].perimeter == f1.steps[0].perimeter
    # 3. «Por Sub-Ind»: patch on F1 -> F2 (the design's patch has only set_group_by)
    st, f2 = run_patch(st, design("C3.3"), assumptions=())
    assert f2.steps[0].group_by[0].name == "Sub-Ind" and [f.turn_seq for f in st.stack] == [1]
    # 4. «volviendo a lo de antes, ¿y el B2B?»: pop=1 applies on F1, not on F2
    patch = design("C3.4")
    assert patch.pop == 1
    st4, f4 = run_patch(st, patch)
    assert (
        f4.steps[0].group_by == () and f4.steps[0].perimeter == f1.steps[0].perimeter
    )  # F1's perimeter, F1's shape
    assert [m.key for m in f4.steps[0].measures] == ["B2B"]
    assert [f.query for f in st4.stack] == [f2]  # F2 is one step back now: going back again alternates


def test_c4_assumption_and_reading_correction():
    transp = filt("Cluster", "Transportation")
    f1 = bound("valor", measures=[REV], perimeter=transp)
    st = persist(
        ConversationState.new("L1").after_data(
            f1,
            assumptions=("Leo «Transportation» como Cluster; en Mid Market sería MM-Cluster.",),
            readings={"transportation": "r1"},
        )
    )
    assert st.assumptions and st.focus.readings == {"transportation": "r1"}
    # 2. «me refería a Mid Market»: swap with reading r2 -> MM-Cluster + Segment MM-PRD; replaces F1 (a correction)
    mm = {"op": "intersect", "args": [filt("MM-Cluster", "Transportation"), filt("Segment", "MM-PRD")]}
    patch = design("C4.2")
    st, f2 = run_patch(
        st, patch, atoms={"m1": atom_of(None, mm, "filter:MM-Cluster", {"filter:Cluster"})},
        assumptions=(), readings={"transportation": "r2"},
    )  # fmt: skip
    assert st.stack == () and st.focus.readings == {"transportation": "r2"} and st.assumptions == ()
    assert {a.dim for a in f2.steps[0].perimeter.args} == {"MM-Cluster", "Segment"}
    # 3. «¿cuál de los dos va peor, Pharma o Transportation?»: a new query (comparar) with the inherited reading
    cmp_q = parse_turn_plan({"type": "query", "steps": [{"id": "s1", "output": "comparar", "measures": [REV_PLAN_ABS],
        "sides": {"perimeters": [filt("Cluster", "Pharma"), mm], "winner": "min"}}]})  # fmt: skip
    assert validate(cmp_q, CAT, BOUND) == []
    st = persist(st.after_data(cmp_q, readings={"transportation": "r2"}))
    assert (
        st.focus.query.steps[0].output == "comparar"
        and len(st.stack) == 1
        and st.focus.readings["transportation"] == "r2"
    )


def test_a_clarification_round_trip_runs_the_chosen_plan_as_it_is():
    from app.agents.consulta.v4.state.model import match_pending

    opts = tuple(
        (k, bound("valor", measures=[{"key": m}], perimeter={"op": "all"}))
        for k, m in (("revenue", "Revenue"), ("margen", "CCI%"), ("crecimiento", "Rev GILC%"))
    )
    st = persist(ConversationState.new("L1").after_clarify(PendingClarification(slot="metric", options=opts)))
    assert st.focus is None and st.pending is not None
    chosen = match_pending("por margen", st)
    assert chosen == opts[1][1]
    st2 = persist(st.after_data(chosen))
    assert st2.pending is None and st2.focus.query.steps[0].measures[0].key == "CCI%"


def test_the_state_after_every_design_turn_is_small():
    """§6.5 retention: the state carries labels, not rows of facts; a long conversation stays well under a few KB."""
    st = ConversationState.new("L1")
    for i in range(10):
        st = st.after_data(
            bound("valor", measures=[REV, REV_PLAN_ABS], perimeter=filt("Sub-CG", "LS")),
            shown=[shown(i + 1, [f"C{j}" for j in range(50)])],
        )
    assert len(json.dumps(st.to_json())) < 60_000
    assert atom_family(st.focus.query.steps[0].perimeter) == "filter:Sub-CG"
