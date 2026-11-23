"""D-AMBIG 2, bug 3 (ISSUE-157): a parenthesis or apposition that names ONE reading of the name fixes the dimension: «RTL (retail)» is
the Sub-CG RTL (its industry word is «retail»), not the Sub-Ind RTL and not a question. The clarifier is looked up in the lexicon like
any phrase and the dimensions of what it finds say which readings it means (SYNTHETIC close, tests/consulta/v4/ambig2_support.py)."""

from __future__ import annotations

import re
from types import SimpleNamespace

import pytest

from app.agents.consulta.v4.resolve import dimensions as DM
from app.agents.consulta.v4.resolve.lexicon import phrase_key
from app.agents.consulta.v4.translate.backends import ReplayMiss
from tests.consulta.v4.ambig2_support import amb2_tools  # noqa: F401  (fixture)
from tests.consulta.v4.e2e_support import REV, ask, data_access, make_engine, mention, q1, s


def _asked(r) -> bool:
    return r.meta.get("outcome") == "clarify" and bool(re.search(r"¿«[^»]+» como ", r.answer_md))


def _not_asked(eng, question) -> bool:
    try:
        return not _asked(ask(eng, question))
    except ReplayMiss:
        return True  # the translator was reached: nothing asked first


@pytest.mark.parametrize(
    "question",
    ["Revenue de RTL (retail)", "¿cómo va RTL (Retail)?", "dame el revenue de RTL (retail)", "RTL (retail) revenue", "Revenue de RTL (el retail)"],
)
def test_a_parenthesis_naming_one_reading_fixes_the_dimension(amb2_tools, question):  # noqa: F811
    assert _not_asked(make_engine(data_access(amb2_tools)), question)


def test_the_name_the_parenthesis_fixes_is_answered_without_a_declared_alternative(amb2_tools):  # noqa: F811
    eng = make_engine(data_access(amb2_tools))
    r = ask(eng, "Revenue de RTL (retail)", q1(s(measures=[REV], perimeter=mention("m2"))))
    assert not _asked(r) and "también existe" not in r.answer_md, r.answer_md


def test_a_parenthesis_naming_a_dimension_word_fixes_it(amb2_tools):  # noqa: F811
    assert _not_asked(make_engine(data_access(amb2_tools)), "Revenue de Omega (cliente)")


def test_cluster_versus_mm_cluster_with_a_parenthesis_naming_both_still_asks(amb2_tools):  # noqa: F811
    """«Gamma (gamma)» names both the Cluster and the MM-Cluster value: no reading is the usual one, ISSUE-096 asks."""
    r = ask(make_engine(data_access(amb2_tools)), "Revenue de Gamma (gamma)")
    assert _asked(r), r.answer_md


# ---------------------------------------------------------------- the rule itself, with a stub lexicon
def _entry(mtype, dim=None, name=None):
    kind = "set" if name else "filter"
    return SimpleNamespace(mtype=mtype, binding=SimpleNamespace(kind=kind, dim=dim, name=name))


class _Lex:
    def __init__(self, table):
        self._t = {phrase_key(k): v for k, v in table.items()}

    def lookup(self, key):
        return self._t.get(key, [])


def _mention(text, span, readings):
    return SimpleNamespace(text=text, span=span, candidates=readings)


COMP = (("Sub-CG", SimpleNamespace(id="r1")), ("Sub-Ind", SimpleNamespace(id="r2")), ("Cluster", SimpleNamespace(id="r3")))


@pytest.mark.parametrize(
    ("text", "span"),
    [("Foo (bar baz)", (0, 13)), ("Foo", (0, 3))],
)
def test_the_clarifier_is_inside_the_mention_or_right_after_it(text, span):
    full = "Revenue de Foo (bar baz)"
    m = _mention(text, span if span[1] == 13 else (11, 14), ())
    clar = DM.clarifier_of(m, text if span[1] == 13 else full)
    assert clar == "bar baz"


@pytest.mark.parametrize("tail", [", es decir bar baz", " - bar baz", " (bar baz)"])
def test_an_apposition_after_the_name_is_a_clarifier(tail):
    m = _mention("Foo", (11, 14), ())
    assert DM.clarifier_of(m, "Revenue de Foo" + tail + " del mes") == "bar baz" or DM.clarifier_of(m, "Revenue de Foo" + tail) == "bar baz"


def test_the_clarifier_can_name_a_reading_lower_in_the_precedence():
    """The precedence ranks Sub-CG above Sub-Ind; a clarifier that only Sub-Ind says is the user's own choice and wins."""
    lex = _Lex({"bar baz": [_entry("dim_value", "Sub-Ind")]})
    m = _mention("Foo (bar baz)", (0, 13), ())
    got = DM.narrow_by_clarifier(m, "Foo (bar baz)", COMP, lex)
    assert [d for d, _r in got] == ["Sub-Ind"]


def test_a_clarifier_that_names_two_readings_keeps_those_two():
    lex = _Lex({"bar baz": [_entry("dim_value", "Sub-CG"), _entry("dim_value", "Cluster")]})
    got = DM.narrow_by_clarifier(_mention("Foo (bar baz)", (0, 13), ()), "Foo (bar baz)", COMP, lex)
    assert [d for d, _r in got] == ["Sub-CG", "Cluster"]


@pytest.mark.parametrize("table", [{}, {"bar baz": [_entry("dim_value", "Sub-CG"), _entry("dim_value", "Sub-Ind"), _entry("dim_value", "Cluster")]}])
def test_a_clarifier_that_names_none_or_all_of_the_readings_decides_nothing(table):
    got = DM.narrow_by_clarifier(_mention("Foo (bar baz)", (0, 13), ()), "Foo (bar baz)", COMP, _Lex(table))
    assert got == COMP


def test_a_clarifier_that_is_an_article_and_a_dimension_word_away_is_still_read():
    lex = _Lex({"iota works": [_entry("dim_value", "Cluster")]})
    got = DM.narrow_by_clarifier(_mention("Foo (el cluster iota works)", (0, 27), ()), "Foo (el cluster iota works)", COMP, lex)
    assert [d for d, _r in got] == ["Cluster"]
