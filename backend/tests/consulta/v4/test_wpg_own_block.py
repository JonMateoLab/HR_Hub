"""WP-G item 4: «¿y todo su bloque?» after a client / Sub-CG is a LOOKUP of the entity's block(s) in the close."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.qpl import load_catalog
from app.agents.consulta.v4.qpl.patch import apply_patch
from app.agents.consulta.v4.state.patches import recognize_followup
from tests.consulta.v4.state.helpers import (
    CLIENT,
    REV,
    REV_PLAN_ABS,
    bound,
    convo,
    filt,
    q,
    ranking_by_client,
)

CAT = load_catalog()


def valor_state(perimeter):
    return convo(bound("valor", measures=[REV, REV_PLAN_ABS], perimeter=perimeter))


def lookup(*codes):
    calls = []

    def fn(perimeter):
        calls.append(perimeter)
        return tuple(codes)

    fn.calls = calls
    return fn


@pytest.mark.parametrize(
    "text",
    [
        "¿Y todo su bloque?",
        "su bloque",
        "¿y en su bloque?",
        "¿Y el bloque de ese cliente?",
        "todo el bloque",
        "¿Y en total de su bloque?",
    ],
)
def test_one_block_is_the_whole_block_total(text):
    st = valor_state(filt(CLIENT, "ACME"))
    r = recognize_followup(q(text), st, CAT, blocks=lookup("JMP"))
    assert r is not None and r.row == "own_block" and not r.clarify
    out = apply_patch(st.focus.query, r.plan, state=st, catalog=CAT)
    s = out.steps[0]
    assert s.output == "valor" and s.measures == st.focus.query.steps[0].measures
    assert (s.perimeter.name, s.perimeter.member) == ("responsable_block", "JMP")
    assert "responsable_block:JMP" in "".join(r.provenance) and "JMP" in r.assumptions[0]


def test_a_sub_cg_has_its_block_too_and_a_ranking_is_rolled_up():
    st = convo(ranking_by_client(filt("Sub-CG", "LS")))
    r = recognize_followup(q("¿Y todo su bloque?"), st, CAT, blocks=lookup("NS"))
    out = apply_patch(st.focus.query, r.plan, state=st, catalog=CAT)
    s = out.steps[0]
    assert s.output == "valor" and not s.group_by and s.order is None and s.limit is None


def test_several_blocks_ask_with_the_blocks_as_options_never_pick():
    st = valor_state(filt(CLIENT, "ACME"))
    r = recognize_followup(q("¿Y todo su bloque?"), st, CAT, blocks=lookup("JMP", "NS"))
    assert r is not None and [o[0] for o in r.clarify] == ["JMP", "NS"]
    assert {o[2].steps[0].perimeter.member for o in r.clarify} == {"JMP", "NS"}
    assert "2 bloques" in r.note_es


@pytest.mark.parametrize("found", [(), None, ("A", "B", "C", "D")])
def test_nothing_found_or_unavailable_is_never_answered_from_a_guess(found):
    st = valor_state(filt(CLIENT, "ACME"))
    assert recognize_followup(q("¿Y todo su bloque?"), st, CAT, blocks=lambda _p: found) is None


def test_without_a_lookup_or_an_entity_it_is_not_this_follow_up():
    st = valor_state(filt(CLIENT, "ACME"))
    assert recognize_followup(q("¿Y todo su bloque?"), st, CAT) is None
    assert (
        recognize_followup(q("¿Y todo su bloque?"), valor_state({"op": "all"}), CAT, blocks=lookup("X"))
        is None
    )
    blockstate = valor_state({"op": "set", "name": "responsable_block", "member": "JMP"})
    assert recognize_followup(q("¿Y todo su bloque?"), blockstate, CAT, blocks=lookup("JMP")) is None
