"""Hold-out stream 2, cause 2: QV-01 / QV-04 classes that a deterministic reader gap caused. «cómo se compara con el plan»
was no base for the reader, so the «compara» cue stayed a mention the translator had to consume with `comparar` and no
sides (QV-01 / QV-14). Synthetic questions only."""

from __future__ import annotations

import pytest


# ---- «cómo se compara con el plan»: the verb is the base's own word (it made the translator reach for `comparar`
# with no sides: QV-01 / QV-14) -----------------------------------------------------------------------------------
@pytest.mark.parametrize(
    "q,base",
    [
        ("¿Cuál es el Revenue de Life Sciences y cómo se compara con el plan?", "plan"),
        ("Sales de LS y cómo compara con su plan", "plan"),
        ("Revenue de LS y cómo se compara con el año pasado", "lfy"),
        ("Revenue de LS, comparado con el año pasado", "lfy"),
    ],
)
def test_a_compare_verb_before_a_base_reads_as_that_base(tools, q, base):
    from app.agents.consulta.v4.ingress.normalize import normalize
    from app.agents.consulta.v4.resolve.mentions import resolve
    from tests.consulta.v4.e2e_support import data_access, make_engine

    eng = make_engine(data_access(tools))
    lex = eng.lexicon()
    t = resolve(normalize(q, lex), lex)
    assert [m.first.binding.key for m in t.mentions if m.type == "vs_cue" and not m.weak] == [base], [(m.id, m.type, m.text) for m in t.mentions]
    assert not [m for m in t.mentions if m.type == "output_cue" and not m.weak], [(m.id, m.type, m.text, m.weak) for m in t.mentions]
    assert not [m for m in t.mentions if m.type == "time"], [(m.id, m.type, m.text) for m in t.mentions]


def test_compare_two_entities_keeps_its_cue(tools):
    from app.agents.consulta.v4.ingress.normalize import normalize
    from app.agents.consulta.v4.resolve.mentions import resolve
    from tests.consulta.v4.e2e_support import data_access, make_engine

    eng = make_engine(data_access(tools))
    lex = eng.lexicon()
    t = resolve(normalize("Compara Life Sciences con Resources en Revenue", lex), lex)
    assert [m for m in t.mentions if m.type == "output_cue" and not m.weak]


def test_a_cue_mention_is_still_no_perimeter_and_an_invented_id_is_still_rejected(tools):
    """The validator does not get looser: these are real errors the repair prompt must keep naming."""
    from tests.consulta.v4.e2e_support import mention, q1, s
    from tests.consulta.v4.ho2_support import qv_codes

    plan = q1(s(measures=[{"key": "Revenue"}], perimeter=mention("m1")))
    assert [c for c, _p in qv_codes(tools, "Compara Revenue", plan)] == ["QV-04"]  # m1 is the «compara» cue
    plan = q1(s(measures=[{"key": "Revenue"}], perimeter=mention("m9")))
    assert [c for c, _p in qv_codes(tools, "Revenue de todo", plan)] == ["QV-04"]
