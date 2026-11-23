"""«Volviendo a lo de antes» (§6.4), a load change in mid-conversation (§6.6) and «He entendido: …» (§8.6)."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.qpl import ValidationContext, load_catalog, parse_turn_plan, validate
from app.agents.consulta.v4.qpl.describe import describe, num, understood
from app.agents.consulta.v4.qpl.patch import PatchError, apply_patch
from app.agents.consulta.v4.state import back, load_change
from app.agents.consulta.v4.state.patches import recognize_followup
from tests.consulta.v4.qpl.examples import E
from tests.consulta.v4.state.helpers import (
    CLIENT,
    REV,
    REV_PLAN_ABS,
    bound,
    convo,
    filt,
    m_axis,
    shown,
    state_with_ranking,
)

CAT = load_catalog()


# ---------------------------------------------------------------- back
@pytest.mark.parametrize(
    "text, pop, rest",
    [
        ("volviendo a lo de antes, ¿y el B2B?", 1, "¿y el B2B?"),
        ("Volviendo a lo anterior: por Sub-Ind", 1, "por Sub-Ind"),
        ("retomando el tema anterior ¿y Sales?", 1, "¿y Sales?"),
        ("volviendo a lo de antes", 1, ""),
        ("¿y el B2B?", 0, "¿y el B2B?"),
        ("volviendo del descanso, hola", 0, "volviendo del descanso, hola"),
    ],
)
def test_split_back(text, pop, rest):
    assert back.split_back(text) == (pop, rest)


def test_effective_pop_after_an_aside_is_the_data_focus_in_force():
    from tests.consulta.v4.state.test_recognizers import valor

    base = convo(valor(), valor(filt("Sub-CG", "AG")))
    assert back.effective_pop(base, 1) == 1
    aside = base.after_meta(
        parse_turn_plan(
            {"type": "query", "steps": [{"id": "s1", "output": "definicion", "definition": {"term": "GILC"}}]}
        )
    )
    assert (
        back.effective_pop(aside, 1) == 0
        and back.effective_pop(aside, 2) == 1
        and back.effective_pop(aside, 0) == 0
    )
    assert back.previous_topic(base).turn_seq == 1 and back.previous_topic(convo(valor())) is None


def test_no_previous_topic_is_a_clarification_with_its_text():
    q_ = back.no_previous_topic()
    assert q_.steps[0].output == "aclarar" and q_.steps[0].clarify.slot == "output"
    assert back.NO_PREVIOUS_TOPIC == "No hay un tema anterior en esta conversación."


# ---------------------------------------------------------------- load change
def test_detect_and_rebase():
    st = state_with_ranking()
    assert load_change.detect(st, "L1") is None and load_change.detect(None, "L2") is None
    lc = load_change.detect(st, "L2", {"L1": "Sep", "L2": "Oct"})
    assert lc.note_es == "La carga ha cambiado (Sep → Oct); repito con la carga actual."
    assert lc.stale_results == 1 and lc.rerun_focus
    assert load_change.detect(st, "L2").note_es.startswith(
        "La carga ha cambiado (L1 → L2)"
    )  # no label: the id itself
    new = load_change.rebase(st, "L2")
    assert (
        new.load_id == "L2" and new.focus == st.focus and new.stack == st.stack
    )  # plans survive: no migration
    assert load_change.rebase(new, "L2") is new


def test_after_a_load_change_the_focus_is_a_plan_and_runs_on_the_new_load():
    st = load_change.rebase(state_with_ranking(), "L2")
    r = recognize_followup_text_regroup(st)
    out = apply_patch(st.focus.query, r, state=st)
    assert validate(out, CAT, ValidationContext(level="bound")) == []  # «¿y por Sub-CG?» needs no old rows


def recognize_followup_text_regroup(st):
    from tests.consulta.v4.state.helpers import q

    return recognize_followup(q("¿y por Sub-CG?", m_axis("m1", "Sub-CG", dim="Sub-CG")), st).plan


def test_references_to_rows_of_the_old_load_are_refused_and_never_mixed():
    st = load_change.rebase(state_with_ranking(), "L2")
    p = recognize_followup_text("el segundo", st)
    with pytest.raises(PatchError) as e:
        apply_patch(st.focus.query, p, state=st)
    assert e.value.error.code == "QV-18" and "otra carga" in e.value.error.message_es
    # the validator says the same through the ResultInfo it is given
    ctx = ValidationContext(focus=st.focus.query, results=st.result_infos(), load_id="L2")
    got = validate(p, CAT, ctx)
    assert got and got[0].code == "QV-18" and "otra carga" in got[0].message_es


def recognize_followup_text(text, st):
    from tests.consulta.v4.state.helpers import q

    return recognize_followup(q(text), st).plan


def test_the_next_data_turn_drops_the_rows_of_the_old_load():
    st = load_change.rebase(state_with_ranking(), "L2")
    assert len(st.results) == 1  # kept until the next turn so that the rejection can say why
    nxt = st.after_data(bound("valor", measures=[REV]), shown=[shown(3, ["X"], load="L2")])
    assert [r.load_id for r in nxt.results] == ["L2"]
    assert st.after_refusal().results == st.results  # a refusal changes no rows


# ---------------------------------------------------------------- describe
def test_every_design_example_has_a_description():
    for eid, ex in E.items():
        plan = parse_turn_plan(ex.plan)
        text = describe(plan)
        assert text and text == describe(plan), eid  # deterministic
        assert understood(plan) == f"He entendido: {text}."
        assert "None" not in text and "{" not in text, (eid, text)


@pytest.mark.parametrize(
    "eid, contains",
    [
        ("E01", ["el valor de Revenue", "frente al plan", "diferencia absoluta", "variación en %"]),
        ("E02", ["ranking", "cliente", "frente al año pasado", "los 3 primeros", "valor absoluto"]),
        ("E04", ["cuántos clientes cumplen", "CCI% menor que 0"]),
        ("E06", ["sin contar dos veces el solape"]),
        ("E07", ["sin pequeñas cuentas"]),
        ("E10", ["la comparación de Revenue", "gana el mayor"]),
        ("E11", ["el puente de Revenue", "Sub-CG"]),
        ("E13", ["las alertas", "ALERTA"]),
        ("E15", ["no hay fuente", "pipeline"]),
        ("E17", ["role_play"]),
        ("C1.3", ["lo mismo que antes", "menor que 0", "sin límite"]),
        ("C3.4", ["el tema anterior", "B2B"]),
    ],
)
def test_descriptions_say_what_the_plan_says(eid, contains):
    text = describe(parse_turn_plan(E[eid].plan))
    for c in contains:
        assert c in text, (eid, text)


def test_bound_plans_are_described_with_their_labels_and_units():
    q_ = bound("ranking", measures=[REV, REV_PLAN_ABS], perimeter={"op": "intersect", "args": [filt("Sub-CG", "LS"), filt("Country/ Location", "Spain")]},
               group_by=[{"kind": "dim", "name": CLIENT}], order={"by": REV_PLAN_ABS, "dir": "asc"}, limit=3,
               condition={"op": "and", "args": [
                   {"op": "cmp", "measure": {"key": "CCI%"}, "cmp": "<", "threshold": {"value": 0, "unit": "ratio"}},
                   {"op": "cmp", "measure": {"key": "Revenue"}, "cmp": ">", "threshold": {"value": 1000, "unit": "k$"}}]})  # fmt: skip
    text = describe(q_)
    assert "Sub-CG LS" in text and "país Spain" in text
    assert "CCI% menor que 0 %" in text and "Revenue mayor que 1.000 k$" in text
    assert "ordenado de menor a mayor" in text


def test_threshold_units_in_the_users_own_terms():
    b2b = bound("conteo", population={"kind": "dim", "name": CLIENT},
                condition={"op": "cmp", "measure": {"key": "B2B"}, "cmp": ">", "threshold": {"value": 0.5, "unit": "ratio"}})  # fmt: skip
    assert "B2B mayor que 0,5" in describe(b2b)  # B2B is a multiple, not a percentage
    months = bound("ranking", measures=[{"key": "Backlog Months"}], group_by=[{"kind": "dim", "name": CLIENT}], order={"by": {"key": "Backlog Months"}, "dir": "asc"},
                   condition={"op": "cmp", "measure": {"key": "Backlog Months"}, "cmp": "<", "threshold": {"value": 6, "unit": "months"}})  # fmt: skip
    assert "6 meses" in describe(months)


def test_num_is_es_es():
    assert [num(x) for x in (1000, 0.5, 1234567.891, 0, -3.25)] == [
        "1.000",
        "0,5",
        "1.234.567,891",
        "0",
        "-3,25",
    ]


def test_the_fallback_sentence_of_8_6():
    plan = bound("valor", measures=[REV, REV_PLAN_ABS], perimeter=filt(CLIENT, "AIRBUS"))
    assert (
        understood(plan)
        == "He entendido: el valor de Revenue y Revenue frente al plan (diferencia absoluta), en cliente AIRBUS."
    )
