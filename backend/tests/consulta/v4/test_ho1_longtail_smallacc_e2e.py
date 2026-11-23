"""Hold-out COLALARGA + SMALLACC (ISSUE-095).

COLALARGA: «cola larga» is a concept of the catalog (parameter `long_tail_k`: clients with Revenue below it, Mid Market's
lens). The ingress reads it as that condition and the answer STATES the definition; the criterion is never dropped («196 de
196») and the threshold is never invented. SMALLACC: «pequeñas cuentas sin cliente» (the label the engine itself prints for
Sub-CG «0») is the small-accounts set, not a Cluster / MM-Cluster / client reading. Synthetic close: Revenue by client 1.175
each (CLIENT-A / B), Sub-CG «0» holds 50."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.ingress.longtail import read_long_tail
from tests.consulta.v4.e2e_support import REV, ask, data_access, make_engine, mention, q1, record, s

OK = ("verified", "verified_with_assumption")
CLIENT = "Master Client Level 1 Name"


@pytest.mark.parametrize(
    ("q", "want"),
    [
        ("¿Cuántos clientes de cola larga hay en MM?", "¿Cuántos clientes con menos de 100 k$ de revenue hay en MM?"),
        ("clientes de la cola larga en MM", "clientes con menos de 100 k$ de revenue en MM"),
        ("¿cuántos clientes hay en la cola larga?", "¿cuántos clientes hay en los clientes con menos de 100 k$ de revenue?"),
        ("cola larga en MM, cuántos", "los clientes con menos de 100 k$ de revenue en MM, cuántos"),
        ("¿Cuántos clientes hay en MM?", None),
    ],
)
def test_long_tail_is_read_as_the_catalog_parameter(q, want):
    out = read_long_tail(q, 100.0)
    assert (out[0] if out else None) == want, out


def test_the_threshold_is_the_parameter_not_a_literal():
    assert read_long_tail("cola larga", 250.0)[0] == "los clientes con menos de 250 k$ de revenue"


def test_the_definition_is_stated_and_the_criterion_is_applied(tools):
    eng = make_engine(data_access(tools))
    asked = "¿Cuántos clientes de cola larga hay en MM?"
    rewritten = read_long_tail(asked, 100.0)[0]
    plan = q1(s("conteo", population={"kind": "dim", "name": CLIENT}, perimeter=mention("m3"),
                condition={"op": "cmp", "measure": REV, "cmp": "<", "threshold": {"number": "n1"}}))
    record(eng, rewritten, plan)
    r = ask(eng, asked)
    assert r.meta["outcome"] in OK, r.answer_md
    assert "Cola larga" in r.answer_md and "menos de 100,00 k$" in r.answer_md, r.answer_md  # the definition, said
    assert "0 de 2" in r.answer_md, r.answer_md  # both synthetic clients are above 100 k$: the criterion WAS applied


# ---- SMALLACC
@pytest.mark.parametrize(
    "q",
    ["revenue de las pequeñas cuentas sin cliente", "revenue de pequeñas cuentas (sin cliente)", "revenue de las cuentas pequeñas", "revenue de las pequeñas cuentas"],
)
def test_small_accounts_are_the_set_never_a_cluster_or_a_client(tools, q):
    from app.agents.consulta.v4.ingress.normalize import normalize
    from app.agents.consulta.v4.resolve.mentions import resolve

    eng = make_engine(data_access(tools))
    lex = eng.lexicon()
    t = resolve(normalize(q, lex), lex)
    ents = [m for m in t.mentions if m.type not in ("metric", "filler")]
    assert len(ents) == 1 and not ents[0].ambiguous, [(m.text, m.type, [c.label for c in m.candidates]) for m in t.mentions]
    assert ents[0].first.binding.kind == "set" and ents[0].first.binding.name == "small_accounts", ents[0].first


def test_the_small_accounts_figure_is_sub_cg_0(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "revenue de las pequeñas cuentas sin cliente", q1(s(measures=[REV], perimeter=mention("m2"))))
    assert r.meta["outcome"] in OK and "50,00" in r.answer_md, r.answer_md
