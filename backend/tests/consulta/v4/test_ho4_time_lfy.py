"""Hold-out cause TIME (ISSUE-118): every phrasing of «last year» next to a metric is the vs-LFY basis (k€ Restated / Prior Year),
never «Sin dato para año pasado»; months that are not loaded stay an honest note. Synthetic phrasings."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.ingress.normalize import normalize
from app.agents.consulta.v4.resolve.mentions import resolve
from app.agents.consulta.v4.resolve.recognizers import RecognizerContext, recognize_no_source
from tests.consulta.v4.e2e_support import ask, data_access, make_engine

LFY_PHRASES = [
    "Revenue año pasado",
    "Sales del año pasado",
    "Revenue LY",
    "Revenue vs PY",
    "Sales frente al PY",
    "Revenue interanual",
    "Revenue respecto al ejercicio anterior",
    "Revenue frente al año fiscal anterior",
    "CCI% del año anterior",
    "Revenue last year",
    "¿qué Revenue tuvo LS el año pasado?",
]


def _table(tools, q):
    lex = make_engine(data_access(tools)).lexicon()
    nq = normalize(q, lex)
    return nq, resolve(nq, lex), lex


@pytest.mark.parametrize("q", LFY_PHRASES)
def test_last_year_phrasings_are_the_lfy_comparison_not_another_period(tools, q):
    nq, t, lex = _table(tools, q)
    assert any(m.type == "vs_cue" and m.first.binding.key == "lfy" and not m.weak for m in t.mentions), [
        (m.text, m.type) for m in t.mentions
    ]
    assert not any(m.type == "time" and m.first.binding.key == "other" for m in t.mentions)
    assert recognize_no_source(RecognizerContext(nq, t, lex)) is None


@pytest.mark.parametrize("q", ["Revenue del mes pasado", "Sales en octubre", "Revenue del trimestre anterior"])
def test_other_periods_stay_an_honest_note(tools, q):
    eng = make_engine(data_access(tools))
    r = ask(eng, q)
    assert r.meta["outcome"] == "honest_no" and "Sin dato" in r.answer_md and not eng.translator.calls


def test_the_definition_of_py_is_still_a_definition(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "¿qué es el PY?")
    assert r.meta["path"] == "recognizer" and "LFY" in r.answer_md and not eng.translator.calls
