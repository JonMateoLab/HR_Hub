"""Bank CT-12 (ISSUE-160): «Revenue de Spain frente a Portugal» asked the engine to read Portugal as the Sub-CG (the usual reading of d0054ff)
while the other side is a country: the translator, coherently, wrote the country, VC-03 found the mention read another way and the turn
ended unverified. A name coordinated with another name that is read in ONE dimension is read in that dimension (the words of the question
fix it, like a dimension word does). SYNTHETIC close: tests/consulta/v4/ambig2_support.py (Kappa = Sub-CG 225 and Sub-Ind 200; ind-a, ind-d =
Sub-Ind only, 400 and 150)."""

from __future__ import annotations

import re

import pytest

from app.agents.consulta.v4.ingress.normalize import normalize
from app.agents.consulta.v4.resolve.mentions import resolve
from tests.consulta.v4.ambig2_support import amb2_tools  # noqa: F401  (fixture)
from tests.consulta.v4.e2e_support import REV, ask, data_access, make_engine, mention, q1, s

OK = ("verified", "verified_with_assumption")


def _compare(eng, question):
    lex = eng.lexicon()
    names = [m for m in resolve(normalize(question, lex), lex).mentions if m.type in ("dim_value", "client", "block") and not m.weak]
    sides = {"perimeters": [mention(m.id) for m in names], "winner": "max"}
    return ask(eng, question, q1(s("comparar", measures=[REV], sides=sides), show=["s1"]))


@pytest.mark.parametrize(
    "question",
    [
        "Revenue de ind-a frente a Kappa",
        "Revenue de Kappa frente a ind-a",
        "ind-a vs Kappa en Revenue",
        "Revenue de ind-a y Kappa",
        "compara ind-a con Kappa en revenue",
    ],
)
def test_a_name_beside_a_value_of_one_dimension_is_read_in_that_dimension(amb2_tools, question):  # noqa: F811
    r = _compare(make_engine(data_access(amb2_tools)), question)
    assert r.meta["outcome"] in OK, (r.meta["outcome"], r.answer_md)
    assert "Leído como Sub-CG" not in r.answer_md, r.answer_md
    assert re.search(r"200,00 k\$", r.answer_md) and "225,00" not in r.answer_md, r.answer_md  # Kappa as the Sub-Ind


def test_alone_the_name_keeps_its_usual_reading(amb2_tools):  # noqa: F811
    eng = make_engine(data_access(amb2_tools))
    lex = eng.lexicon()
    name = next(m for m in resolve(normalize("Revenue de Kappa", lex), lex).mentions if m.type == "dim_value")
    r = ask(eng, "Revenue de Kappa", q1(s(measures=[REV], perimeter=mention(name.id))))
    assert "Leído como Sub-CG Kappa" in r.answer_md, r.answer_md
