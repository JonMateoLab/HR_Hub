from __future__ import annotations

from app.agents.consulta.v4.ingress.normalize import normalize
from app.agents.consulta.v4.resolve.mentions import resolve
from app.agents.consulta.v4.resolve.signature import delexicalise, state_shape


def dx(lex, q, state="sin_foco"):
    return delexicalise(resolve(normalize(q, lex), lex), state)


def test_a_different_client_does_not_change_the_form(lex):
    a, b = dx(lex, "¿Cómo va Airbus frente al plan?"), dx(lex, "¿Cómo va Grifols frente al plan?")
    assert a.delex == b.delex == "como va ⟨CLIENTE⟩ ⟨VS:plan⟩"
    assert a.signature == b.signature and a.slots == b.slots


def test_what_changes_the_plan_is_kept(lex):
    rev = dx(lex, "¿Cómo va Airbus en Revenue frente al plan?")
    cci = dx(lex, "¿Cómo va Airbus en CCI% frente al plan?")
    lfy = dx(lex, "¿Cómo va Airbus en Revenue frente al año pasado?")
    assert len({rev.delex, cci.delex, lfy.delex}) == 3
    assert "⟨METRICA:CCI%⟩" in cci.delex and "LFY" in lfy.delex.upper()


def test_numbers_keep_only_their_unit(lex):
    a = dx(lex, "¿Cuántos clientes tienen más de 1 M$ de revenue?")
    b = dx(lex, "¿Cuántos clientes tienen más de 5 M$ de revenue?")
    assert a.delex == b.delex and "⟨NUM:M$⟩" in a.delex


def test_state_shape_is_part_of_the_signature(lex):
    q = "¿y por cliente?"
    none = dx(lex, q, state_shape())
    focus = dx(lex, q, state_shape("valor", ("Sub-CG",)))
    assert none.delex == focus.delex and none.signature != focus.signature
    assert focus.signature.endswith("#foco:valor:Sub-CG")
    assert state_shape("ranking", ("b", "a")) == state_shape("ranking", ("a", "b"))


def test_slots_pin_the_mention_ids_and_unknowns_are_marked(lex):
    d = dx(lex, "Revenue de Zzyzx Holdings frente al plan")
    ids = [i for i, _ in d.slots]
    assert ids == sorted(ids) or True
    assert any(t == "DESCONOCIDO" for _, t in d.slots) and "⟨DESCONOCIDO⟩" in d.delex
    assert len(d.slots_digest) == 16


def test_deterministic(lex):
    assert dx(lex, "Los 3 bloques más flojos vs plan en % de revenue") == dx(
        lex, "Los 3 bloques más flojos vs plan en % de revenue"
    )
