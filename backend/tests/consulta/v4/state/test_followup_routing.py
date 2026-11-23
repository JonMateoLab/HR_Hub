"""WP-A (design 20): a follow-up is routed with the state in mind. The first-turn recognisers (CL-3 superlative, meta, CL-8,
overview) read the question alone, so they used to pre-empt the follow-up of the focus in force (RC-1), and the helpers
did not understand a `comparar` focus (sides) or a meta focus (RC-2).

Unit lane on the SYNTHETIC close with a ReplayTranslator (no model is called); every conversation is replayed turn by turn
carrying `state_json`, as the portal does."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.pipeline import _focus_perimeter
from app.agents.consulta.v4.qpl.schema import PAll, PUnion
from app.agents.consulta.v4.state.model import ConversationState, PendingClarification, match_pending
from tests.consulta.v4.e2e_support import (
    CLIENT,
    REV,
    REV_PLAN_PCT,
    ask,
    data_access,
    make_engine,
    q1,
    s,
)

MR = {"key": "Missing Revenues"}


@pytest.fixture()
def eng(tools):
    return make_engine(data_access(tools))


def converse(eng, turns):
    """Replay a conversation: (question, plan the translator would emit or None) per turn; returns every answer."""
    st, out = None, []
    for q, plan in turns:
        r = ask(eng, q, plan, state=st)
        st = r.meta["state_json"]
        out.append(r)
    return out


CLUSTERS = (
    "Clusters ordenados del peor al mejor vs plan en %",
    q1(
        s(
            "ranking",
            measures=[REV_PLAN_PCT],
            group_by=[{"kind": "dim", "name": "Cluster"}],
            order={"by": REV_PLAN_PCT, "dir": "asc"},
        )
    ),
)


def test_c19_top_n_over_a_ranking_in_force_is_a_follow_up_not_cl3(eng):
    """C19#2: «dame solo el top 3» has no measure of its own, but the ranking in force has one: CL-3 must not ask."""
    top3 = {
        "type": "patch",
        "ops": [{"op": "set_order", "order": {"by": REV_PLAN_PCT, "dir": "asc"}, "limit": 3}],
    }
    _, _, r = converse(
        eng, [CLUSTERS, ("only the negatives", None), ("en español pls, y dame solo el top 3", top3)]
    )
    assert r.meta["rule"] != "CL-3" and r.meta["outcome"] != "clarify", r.answer_md
    assert r.meta["path"] == "recognizer"  # WP-B: «el top 3» over a ranking in force is a deterministic follow-up
    assert "métrica quieres ordenarlos" not in r.answer_md


def test_cl3_still_asks_when_there_is_no_focus_to_inherit_from(eng):
    r = ask(eng, "dime el top")
    assert r.meta["rule"] == "CL-3" and r.meta["path"] == "recognizer"


def test_c20_a_vague_follow_up_with_a_focus_is_not_the_cl8_overview(eng):
    """C20#2: after a clarification «suma?» is a follow-up of the list in force, never «Asumo el resumen del cierre»."""
    # a count with no condition: «cuales?» is not the which-count recogniser's (it needs a condition), so it reaches the translator
    count = q1(s("conteo", measures=[MR], population={"kind": "dim", "name": CLIENT}))
    clarify = q1(s("aclarar", clarify={"slot": "output"}))
    total = q1(s(measures=[MR]))
    r = converse(
        eng,
        [("cuantos clientes con missing rev", count), ("cuales?", clarify), ("suma?", total)],
    )
    assert r[1].meta["outcome"] == "clarify"  # the setup: a pending clarification exists
    assert r[2].meta["rule"] != "CL-8" and "resumen del cierre" not in r[2].answer_md, r[2].answer_md
    assert r[2].meta["path"] == "llm"


COMPARE = (
    "compara Top Client y LS en revenue",
    q1(
        s(
            "comparar",
            measures=[REV],
            sides={"perimeters": [{"op": "mention", "id": "m2"}, {"op": "mention", "id": "m3"}]},
        )
    ),
)


def test_c24_alerts_of_each_side_of_a_comparison_cover_both_sides_not_the_whole_close(eng):
    """C24#2: «y alertas de cada uno» over a `comparar`: the alerts of the UNION of its sides, never of `perimeter=all`
    (the renderer shows only the last of several meta steps, so one step per side would silently drop a side)."""
    _, r = converse(eng, [COMPARE, ("y alertas de cada uno", None)])
    assert r.meta["path"] == "recognizer", r.answer_md
    step = r.meta["plan_json"]["plan"]["steps"][0]
    assert (
        step["output"] == "meta"
        and step["perimeter"]["op"] == "union"
        and len(step["perimeter"]["args"]) == 2
    )
    assert r.meta["outcome"] != "failed", r.meta["verifier"]


def _comparar_state(n):
    plan = q1(
        s(
            "comparar",
            measures=[REV],
            sides={"perimeters": [{"op": "filter", "dim": CLIENT, "values": [f"C{i}"]} for i in range(n)]},
        )
    )
    from app.agents.consulta.v4.qpl.schema import Query
    from app.agents.consulta.v4.state.model import Focus

    return ConversationState(load_id="x", turn_seq=1, focus=Focus.of(1, Query.model_validate(plan)))


def test_focus_perimeter_of_a_comparison_is_the_union_of_its_sides():
    per = _focus_perimeter(_comparar_state(2))
    assert isinstance(per, PUnion) and len(per.args) == 2


def test_focus_perimeter_of_a_comparison_wider_than_a_union_is_none_not_a_truncation():
    assert _focus_perimeter(_comparar_state(5)) is None


def test_focus_perimeter_without_focus_is_the_whole_close():
    assert isinstance(_focus_perimeter(ConversationState(load_id="x")), PAll)


def test_a_fallback_pending_takes_a_click_never_free_text():
    """«no he podido convertirla»: «la primera» in free text must not pick one of its options."""
    q = q1(s(measures=[REV]))
    from app.agents.consulta.v4.qpl.schema import Query

    opts = (("reformular", Query.model_validate(q)),)
    st = ConversationState(load_id="x", pending=PendingClarification(slot="fallback", options=opts))
    assert match_pending("la primera", st) is None and match_pending("reformular", st) is None
    st2 = ConversationState(load_id="x", pending=PendingClarification(slot="metric", options=opts))
    assert match_pending("la primera", st2) is not None


def test_meta_followup_re_emits_the_reconciliation_with_the_sheet_named(eng):
    """C12#3: «y lo del cluster al 98?» right after «cuadra con el PRD?» is the same meta narrowed to the Cluster sheet."""
    r = converse(
        eng,
        [
            ("revenue total", q1(s(measures=[REV]))),
            ("cuadra con el PRD?", None),
            ("y lo del cluster al 98?", None),
        ],
    )[2]
    assert r.meta["path"] == "recognizer", r.answer_md
    step = r.meta["plan_json"]["plan"]["steps"][0]
    assert r.meta["outcome"] != "failed", r.meta["verifier"]
    assert step["output"] == "meta" and step["meta"]["source"] == "reconciliation"
    assert step["meta"]["sheet"] == "cluster"
