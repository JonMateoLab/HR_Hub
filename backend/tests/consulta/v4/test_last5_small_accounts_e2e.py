"""Golden G12 (v4j-nightly): «separa las pequeñas cuentas» asks for both halves (`qpl/separate.py`; the VC-03 net is in verify/test_bank_small_accounts_separated.py). SYNTHETIC close: MM-Cluster MM-<x>, Segment MM-PRD, classification «Accenture Edge», Sub-CG Top Client / LS / I&S / 0."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.ingress.normalize import normalize
from app.agents.consulta.v4.resolve.mentions import resolve
from tests.consulta.v4.e2e_support import ask, data_access, make_engine, mention, q1, s

OK = ("verified", "verified_with_assumption")
CCI = {"key": "CCI%"}


def _ids(eng, q, *types):
    lex = eng.lexicon()
    return [m.id for m in resolve(normalize(q, lex), lex).mentions if m.type in types and not m.weak]


# ------------------------------------------------------------------------------------ G12: separate the small accounts
SEPARATE = [
    "¿Qué explica la desviación de Sales vs plan? Separa las pequeñas cuentas.",
    "Explícame la desviación de Sales frente al plan, separando las pequeñas cuentas",
    "¿Por qué estamos bajo plan en Sales? Pon aparte las pequeñas cuentas",
]


@pytest.mark.parametrize("q", SEPARATE)
@pytest.mark.parametrize("side", ["only", "not"])
def test_separating_the_small_accounts_shows_the_whole_close_and_the_small_accounts(tools, q, side):
    eng = make_engine(data_access(tools))
    small = {"op": "set", "name": "small_accounts", "member": None}
    ids = _ids(eng, q, "set")
    m = mention(ids[0]) if ids else small
    per = m if side == "only" else {"op": "not", "arg": m, "within": {"op": "all"}}
    sales = {"key": "Sales", "vs": {"base": "plan", "form": "abs"}}
    r = ask(eng, q, q1(s("drivers", measures=[{"key": "Sales"}, sales], perimeter=per)))
    assert r.meta["outcome"] in OK, r.answer_md
    assert "todo el cierre" in r.answer_md and "pequeñas cuentas" in r.answer_md, r.answer_md
    assert r.answer_md.count("```ui") == 2, r.answer_md


def test_separating_something_else_or_leaving_the_small_accounts_out_is_left_alone():
    from app.agents.consulta.v4.qpl.schema import MeasureSpec, PNot, PSet, Query, Step
    from app.agents.consulta.v4.qpl.separate import separate_small_accounts

    st = Step(
        id="s1",
        output="drivers",
        perimeter=PNot(arg=PSet(name="small_accounts")),
        measures=(MeasureSpec(key="Sales"),),
    )
    q = Query(steps=(st,))
    assert separate_small_accounts(q, "¿Qué explica Sales sin las pequeñas cuentas?") is q
    assert separate_small_accounts(q, "Separa por cluster el Sales") is q
