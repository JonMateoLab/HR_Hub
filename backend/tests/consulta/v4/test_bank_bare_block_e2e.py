"""Bank RS-22 / TC-23 (ISSUE-161): «cartera» with no block name (decision of the controller D-CARTERA: «cartera» is the Responsable block) is a set with NO
member, «all the blocks». The translator intersected it with the name or the segment the question really asks about («la cartera Beta»,
«Cartera débil: Top Clients con …»), so the perimeter lost every row outside the blocks: the first answered «no tiene filas» (a false
absence, verified), the second a list of one client. A bare block noun beside a perimeter that is not a block is no restriction: it is dropped,
the mention is consumed and the answer says so. SYNTHETIC close of ambig2_support (the client Beta has no Responsable block)."""

from __future__ import annotations

import re

import pytest

from app.agents.consulta.v4.ingress.normalize import normalize
from app.agents.consulta.v4.resolve.mentions import resolve
from tests.consulta.v4.ambig2_support import amb2_tools  # noqa: F401  (fixture)
from tests.consulta.v4.e2e_support import REV, ask, data_access, make_engine, mention, q1, s

OK = ("verified", "verified_with_assumption")


def _ask(eng, question):
    lex = eng.lexicon()
    ms = resolve(normalize(question, lex), lex).mentions
    noun = next(m for m in ms if m.type == "set" and m.first.binding.name == "responsable_block")
    name = next(m for m in ms if m.type in ("client", "dim_value") and not m.weak)
    per = {"op": "intersect", "args": [mention(noun.id), mention(name.id)]}
    return ask(eng, question, q1(s(measures=[REV], perimeter=per)))


@pytest.mark.parametrize(
    "question",
    ["¿Cuánto es la cartera Beta en Revenue?", "Revenue de la cartera Beta", "dame la cartera Beta: revenue", "cartera Beta revenue"],
)
def test_a_block_noun_beside_a_name_that_is_not_a_block_does_not_empty_the_perimeter(amb2_tools, question):  # noqa: F811
    r = _ask(make_engine(data_access(amb2_tools)), question)
    assert r.meta["outcome"] in OK, (r.meta["outcome"], r.answer_md)
    assert "no tiene filas" not in r.answer_md, r.answer_md
    assert re.search(r"200,00 k\$", r.answer_md), r.answer_md
    assert "bloques de Responsable" in r.answer_md, r.answer_md  # the dropped restriction is said


def test_the_block_noun_with_a_real_block_keeps_its_perimeter(amb2_tools):  # noqa: F811
    eng = make_engine(data_access(amb2_tools))
    lex = eng.lexicon()
    ms = resolve(normalize("Revenue de la cartera JMP", lex), lex).mentions
    blk = next(m for m in ms if m.type == "block")
    r = ask(eng, "Revenue de la cartera JMP", q1(s(measures=[REV], perimeter=mention(blk.id))))
    assert "Responsable JMP" in r.answer_md or "JMP" in r.answer_md, r.answer_md
