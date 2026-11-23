"""Hold-out cause BRIDGE (ISSUE-119): «puente», «del plan al real», «qué explica la diferencia» map to the bridge output, not to
«No encuentro un concepto llamado puente». Mention-level, synthetic phrasings."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.ingress.normalize import normalize
from app.agents.consulta.v4.resolve.mentions import resolve
from tests.consulta.v4.e2e_support import data_access, make_engine

BRIDGE_PHRASES = [
    "puente de Revenue contra plan",
    "dame el puente del Revenue del plan al real",
    "Revenue del plan al real",
    "bridge de Sales frente al plan",
    "puente plan a real de Sales",
    "¿qué explica la diferencia con el plan del Revenue?",
    "¿qué explica la diferencia del Revenue frente a plan?",
    "¿qué explica la diferencia vs plan de Sales?",
]


@pytest.mark.parametrize("q", BRIDGE_PHRASES)
def test_bridge_phrasings_read_as_the_bridge_output(tools, q):
    lex = make_engine(data_access(tools)).lexicon()
    t = resolve(normalize(q, lex), lex)
    outs = [m for m in t.mentions if m.type == "output_cue" and not m.weak and m.first.binding.key in ("puente", "drivers")]
    assert outs and outs[0].first.binding.key == "puente", [(m.text, m.type, m.first.binding.key) for m in t.mentions]
    assert not t.unknown, [u.text for u in t.unknown]
    if "al real" not in q and "a real" not in q:  # «del plan al real» IS the plan-to-actual walk: the bridge cue carries the base
        assert any(m.type == "vs_cue" and m.first.binding.key == "plan" and not m.weak for m in t.mentions)


def test_a_why_without_a_base_stays_drivers(tools):
    lex = make_engine(data_access(tools)).lexicon()
    t = resolve(normalize("¿por qué baja el Revenue?", lex), lex)
    assert any(m.type == "output_cue" and m.first.binding.key == "drivers" for m in t.mentions)
