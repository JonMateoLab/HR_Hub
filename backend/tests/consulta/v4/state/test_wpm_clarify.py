"""Trait 5 of the v2 -> v4 merge: a follow-up that points at a referent the conversation does not hold, or at a word with
several readings, is ASKED about (never answered as a guess presented as verified). Recogniser lane: typed states and
reader-shaped mentions; the clarification is `Recognized.ask` with the options the CODE builds.

Turn texts from the cset-design chains K22, K41, K60, K61 (texts only; no real figures)."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.qpl.schema import Query
from app.agents.consulta.v4.state.model import shown_step
from app.agents.consulta.v4.state.patches import recognize_followup
from tests.consulta.v4.state.helpers import (
    CLIENT,
    REV,
    Bd,
    Mn,
    Rd,
    bound,
    convo,
    filt,
    m_client,
    q,
    ranking_by_client,
)

MISSING = {"key": "Missing Revenues"}
CCI = {"key": "CCI%"}


def rec(text, state, *ms):
    return recognize_followup(q(text, *ms), state)


def valor_state(perimeter, *measures):
    return convo(bound("valor", measures=list(measures or [REV]), perimeter=perimeter))


# ---------------------------------------------------------------- K22 #3 / K41 #4: «el otro» with no second element
@pytest.mark.parametrize(
    "text",
    ["¿Y el otro grande?", "¿Y el otro?", "¿Y sin el otro?", "¿Y comparado con el otro?", "Ahora el otro cliente"],
)
def test_the_other_one_with_no_second_element_in_context_is_asked(text):
    st = valor_state({"op": "all"})  # K22: Renfe -> Mid Market -> SPP entero: three answers, no «other big one»
    r = rec(text, st)
    assert r is not None and r.row == "referent" and r.ask, text
    assert r.clarify == () and "el otro" in r.note_es.lower()
    spec = shown_step(r.plan).clarify
    assert shown_step(r.plan).output == "aclarar" and spec is not None and spec.slot == "perimeter"


def test_k41_4_the_other_after_two_exclusions_is_asked():
    per = {"op": "intersect", "args": [filt("Cluster", "Pharma"),
           {"op": "not", "arg": {"op": "union", "args": [filt(CLIENT, "SANOFI"), filt(CLIENT, "NOVARTIS")]}}]}  # fmt: skip
    r = rec("¿Y sin el otro?", valor_state(per, CCI))
    assert r is not None and r.row == "referent" and r.ask


def test_the_other_of_a_two_sided_comparison_is_not_asked_here():
    st = convo(bound("comparar", measures=[REV],
                     sides={"perimeters": [filt("Sub-CG", "LS"), filt("Sub-CG", "CGS")], "winner": "none"}))  # fmt: skip
    r = rec("¿Y el otro?", st)
    assert r is None or r.row != "referent"


def test_the_other_with_a_named_entity_is_not_a_referent_question():
    st = valor_state({"op": "all"})
    r = rec("¿Y el otro, Sonae?", st, m_client("m1", "Sonae", "SONAE"))
    assert r is None or r.row != "referent"


# ---------------------------------------------------------------- K61: «¿Y el mejor?» after ONE figure
@pytest.mark.parametrize("text", ["¿Y el mejor?", "¿Y la peor?", "El mejor"])
def test_the_best_after_a_single_figure_asks_best_by_what_among_what(text):
    st = valor_state(filt(CLIENT, "PUIG"), MISSING)
    r = rec(text, st)
    assert r is not None and r.row == "referent" and r.ask, text
    assert [o[0] for o in r.clarify] == ["mas", "menos"]
    for _id, label, query in r.clarify:
        s = query.steps[0]
        assert s.output == "ranking" and s.group_by[0].name == CLIENT and s.measures[0].key == "Missing Revenues"
        assert "Missing Revenues" in label
    assert r.clarify[0][2].steps[0].order.dir == "desc" and r.clarify[1][2].steps[0].order.dir == "asc"


def test_k61_3_the_option_answers_with_the_one_client_asked_for_and_then_them_has_no_referent():
    st = valor_state(filt(CLIENT, "PUIG"), MISSING)
    best = rec("¿Y el mejor?", st).clarify[0][2]
    assert best.steps[0].limit == 1  # «el que más tiene» is ONE client, not a top 5
    after = convo(best)
    r = rec("¿Y sin ellos?", after)
    assert r is not None and r.row == "referent" and r.ask


def test_the_best_over_a_list_is_not_a_clarification_the_rows_are_there():
    r = rec("¿Y el mejor?", convo(bound("valor", measures=[REV]), (ranking_by_client(), [])))
    assert r is None or r.row != "referent"


# ---------------------------------------------------------------- K60: a word with several catalog readings
def _industrial(default="r1"):
    return Mn(
        "m1", "dim_value", "industrial",
        (Rd("r1", Bd("filter", dim="Cluster", values=("Industrial Equipment",))),
         Rd("r2", Bd("filter", dim="Sub-CG", values=("IE", "I&S"))),
         Rd("r3", Bd("filter", dim="Industry", values=("INDUSTRIALS",)))),
        default,
    )  # fmt: skip


def test_k60_1_a_new_restriction_on_a_word_with_several_readings_asks_with_the_readings_as_options():
    st = valor_state(filt(CLIENT, "AIRBUS GROUP"), {"key": "Total Backlog"})
    r = rec("¿Y ahora el industrial?", st, _industrial())
    assert r is not None and r.row == "referent" and r.ask
    assert len(r.clarify) == 3
    for _id, _label, query in r.clarify:
        s = query.steps[0]
        assert s.output == "valor" and [m.key for m in s.measures] == ["Total Backlog"]
    assert shown_step(r.plan).clarify.slot == "reading" and shown_step(r.plan).clarify.mention == "m1"


def test_a_word_with_several_readings_of_the_focus_family_is_still_a_swap():
    st = valor_state(filt("Sub-CG", "LS"))
    two_subcgs = Mn("m1", "dim_value", "industrial",
                    (Rd("r1", Bd("filter", dim="Sub-CG", values=("IE",))),
                     Rd("r2", Bd("filter", dim="Cluster", values=("Industrial Equipment",)))), "r1")  # fmt: skip
    r = rec("¿Y ahora el industrial?", st, two_subcgs)
    assert r is not None and r.row == "swap" and not r.ask


# ---------------------------------------------------------------- the plan of a clarification is a Query and never a figure
def test_a_clarification_plan_carries_no_figure_and_is_an_aclarar_query():
    r = rec("¿Y el otro grande?", valor_state({"op": "all"}))
    assert isinstance(r.plan, Query) and len(r.plan.steps) == 1
