"""D-AMBIG 2, bug 1 (ISSUE-155): a name matches a dimension value ONLY as the whole value or a declared alias, never as a fragment of
another value. «JMP» / «AG» are Responsable blocks; the Portfolio value is «PTF.JMP» / «PTF.AG», a different thing, so the name does
not ask «¿bloque o Portfolio?» (SYNTHETIC close, tests/consulta/v4/ambig2_support.py)."""

from __future__ import annotations

import re

import pytest

from app.agents.consulta.v4.ingress.normalize import normalize
from app.agents.consulta.v4.resolve.mentions import resolve
from tests.consulta.v4.ambig2_support import amb2_tools  # noqa: F401  (fixture)
from tests.consulta.v4.e2e_support import REV, ask, data_access, make_engine, mention, q1, s

PHRASINGS = ["Revenue de {n}", "{n} revenue", "¿cómo va {n}?", "dame el revenue de {n}", "¿cuánto factura {n}?"]


def _dims(eng, text):
    lex = eng.lexicon()
    t = resolve(normalize(text, lex), lex)
    m = next(x for x in t.mentions if x.type in ("block", "dim_value", "client", "set") and not x.weak)
    return {(r.binding.dim or r.binding.name) for r in m.candidates}


@pytest.mark.parametrize("block", ["JMP", "AG", "NS"])
def test_a_block_code_is_not_a_fragment_of_the_portfolio_value(amb2_tools, block):  # noqa: F811
    dims = _dims(make_engine(data_access(amb2_tools)), f"Revenue de {block}")
    assert "Portfolio" not in dims and "responsable_block" in dims, dims


def test_the_whole_portfolio_value_still_reads(amb2_tools):  # noqa: F811
    eng = make_engine(data_access(amb2_tools))
    assert "Portfolio" in _dims(eng, "Revenue de PTF.JMP")


@pytest.mark.parametrize("phrasing", PHRASINGS)
def test_a_block_code_is_not_asked_against_the_portfolio(amb2_tools, phrasing):  # noqa: F811
    eng = make_engine(data_access(amb2_tools))
    q = phrasing.format(n="JMP")
    r = ask(eng, q, q1(s(measures=[REV], perimeter=mention("m2"))))
    assert r.meta["outcome"] != "clarify" and not re.search(r"¿«[^»]+» como ", r.answer_md), r.answer_md
    assert "Portfolio" not in r.answer_md.splitlines()[0], r.answer_md


def test_an_undeclared_prefix_is_not_an_alias_of_a_value(amb2_tools):  # noqa: F811
    """«Qux» is a fragment of the MM-Cluster «PRD-Qux»: it names nothing in the close (the declared alias is «Portugal»)."""
    eng = make_engine(data_access(amb2_tools))
    lex = eng.lexicon()
    fragment = resolve(normalize("Revenue de Qux", lex), lex)
    assert not any(r.binding.dim == "MM-Cluster" for m in fragment.mentions for r in m.candidates), fragment.mentions
    whole = resolve(normalize("Revenue de PRD-Qux", lex), lex)
    assert any(r.binding.dim == "MM-Cluster" for m in whole.mentions for r in m.candidates), whole.mentions


def test_the_declared_alias_of_a_prefixed_value_is_kept():
    """`ambiguities: portugal` declares «Portugal» as the MM-Cluster «PRD-Portugal»: a declared alias is not a fragment."""
    from app.agents.consulta.v4.resolve.lexicon import Lexicon

    class _Data:
        load_id, period_label = "x", "Sep FY27"

        def period_tokens(self):
            return ()

        def dimension_values(self, dim, limit):
            if dim == "MM-Cluster":
                return ["PRD-Portugal", "PRD-Qux"]
            raise KeyError(dim)

    lex = Lexicon.build(None, _Data())
    keys = {" ".join(k) for k, es in lex.index.items() if any(e.binding.dim == "MM-Cluster" for e in es)}
    assert "portugal" in keys and "qux" not in keys, keys
