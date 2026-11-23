"""Reader gaps that kept design examples out of the example library (E02, E09, E11, RS-01/03, C3.4): one rule each."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.ingress.normalize import normalize
from app.agents.consulta.v4.qpl import MentionInfo, ValidationContext, load_catalog, parse_turn_plan, validate
from app.agents.consulta.v4.resolve.mentions import resolve
from app.agents.consulta.v4.state.model import ConversationState
from app.agents.consulta.v4.state.patches import PatchQuestion, recognize_followup
from tests.consulta.v4.state.helpers import REV, REV_PLAN_ABS, bound
from tests.consulta.v4.translate.seeds import lexicon


@pytest.fixture(scope="module")
def lex():
    return lexicon()


def table(lex, q):
    return resolve(normalize(q, lex), lex)


@pytest.mark.parametrize(
    "q, value, unit",
    [("los tres peores clientes", 3, "count"), ("dame un par de clientes", 2, "count"),
     ("una docena de bloques", 12, "count"), ("top veinte clientes", 20, "count"),
     ("menos de seis meses de backlog", 6, "months")],
)  # fmt: skip
def test_spelled_numbers(lex, q, value, unit):
    (n,) = table(lex, q).numbers
    assert (n.value, n.unit_hint) == (value, unit)


@pytest.mark.parametrize(
    "q", ["¿cuál de los dos va peor, Pharma o Transportation?", "compara los dos", "un cliente"]
)
def test_an_article_or_a_back_reference_is_no_number(lex, q):
    assert not table(lex, q).numbers


def test_e02_deviation_beside_an_explicit_base_is_one_vs(lex):
    t = table(lex, "Los tres clientes con más desviación respecto al año pasado")
    vs = [m for m in t.mentions if m.type == "vs_cue" and not m.weak]
    assert [m.first.binding.key for m in vs] == ["lfy"]
    dev = next(m for m in t.mentions if m.text == "desviación")
    assert dev.weak and dev.qualifies == vs[0].id
    assert next(n for n in t.numbers).value == 3
    # alone, «desviación» is still the plan cue of the catalog
    alone = table(lex, "desviación de Revenue")
    assert [m.first.binding.key for m in alone.mentions if m.type == "vs_cue" and not m.weak] == ["plan"]


def test_e09_backlog_next_to_its_axis_reads_as_the_measure_the_axis_breaks_down(lex):
    m = table(lex, "Backlog por trimestre de este año").mentions[0]
    assert m.defaulted and m.default_reading == "r1"
    assert [r.binding.key for r in m.candidates] == ["Current FY Backlog", "Total Backlog"]
    assert "backlog_trimestre" not in (m.first.note or "x") and m.first.note
    # the horizon axis breaks down the total; a measure written in full is what the user asked for
    assert table(lex, "backlog por horizonte").mentions[0].first.binding.key == "Total Backlog"
    assert table(lex, "Total Backlog por trimestre").mentions[0].first.binding.key == "Total Backlog"
    assert not table(lex, "backlog de Airbus").mentions[0].defaulted  # no axis, no policy


def test_e11_por_que_on_a_variation_is_the_bridge_unless_one_group_is_named(lex):
    why = table(lex, "¿Por qué estamos por debajo del plan de Revenue?").mentions[0]
    assert why.default_reading == "r1" and [r.binding.key for r in why.candidates] == ["puente", "drivers"]
    one = table(lex, "¿Por qué mi cartera NS está por debajo del plan?").mentions[0]
    assert [r.binding.key for r in one.candidates] == ["drivers", "puente"]
    plain = table(lex, "¿por qué baja el Revenue?").mentions[0]  # no variation: nothing to bridge
    assert [r.binding.key for r in plain.candidates] == ["drivers"]


def test_rs01_mi_cartera_is_the_lens_block_not_the_portfolio_axis(lex):
    t = table(lex, "¿Cómo va mi cartera NS en Revenue contra plan?")
    cartera, ns = t.mentions[0], t.mentions[1]
    assert cartera.weak and cartera.qualifies == ns.id and cartera.first.binding.name == "responsable_block"
    assert ns.first.binding.member == "NS" and ns.default_reading == "r1" and not ns.ambiguous  # no Portfolio twin (ISSUE-155)
    bare = table(lex, "¿Qué cartera tiene mejor CCI%?").mentions[
        0
    ]  # the word alone: the block set, and ONLY the block set (controller 2026-11-05: «portfolio» is the Portfolio field)
    assert bare.first.binding.kind == "set" and bare.default_reading == "r1"
    assert not any(r.binding.dim == "Portfolio" for r in bare.candidates)


def test_c3_4_back_cue_is_one_mention_the_patch_consumes(lex):
    q = "volviendo a lo de antes, ¿y el B2B?"
    t = table(lex, q)
    back = t.mentions[0]
    assert back.text == "volviendo a lo de antes" and back.first.binding.key == "back"
    top = {"op": "set", "name": "top_client"}
    st = ConversationState.new("L1").after_data(bound("valor", measures=[REV, REV_PLAN_ABS], perimeter=top))
    st = st.after_data(
        bound("ranking", measures=[REV], perimeter=top, group_by=[{"kind": "dim", "name": "Sub-Ind"}])
    )
    r = recognize_followup(PatchQuestion(text=q, mentions=t.mentions, numbers=t.numbers), st)
    assert r is not None and r.plan.pop == 1
    # QV-05: a patch that goes back uses the cue; any other plan leaves it unused
    cat = load_catalog()
    ctx = ValidationContext(mentions={"m1": MentionInfo("m1", "back_cue", "back")})
    patch = parse_turn_plan(
        '{"type":"patch","pop":1,"ops":[{"op":"set_measures","measures":[{"key":"B2B"}]}]}'
    )
    assert not [e for e in validate(patch, cat, ctx) if e.code == "QV-05"]
    no_pop = parse_turn_plan('{"type":"patch","ops":[{"op":"set_measures","measures":[{"key":"B2B"}]}]}')
    assert [e.code for e in validate(no_pop, cat, ctx) if e.code == "QV-05"]
