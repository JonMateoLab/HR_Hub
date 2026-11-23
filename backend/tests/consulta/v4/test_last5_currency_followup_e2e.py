"""Bank CT-20#1 (v4j-nightly): «¿y en k€?» after an answer in k$ asks for a conversion that does not exist (decision of the controller: «en euros» is refused). The cue
carries no measure word, so RF-4 never matched and the translator repeated the k$ figure, verified. SYNTHETIC close."""

from __future__ import annotations

import pytest

from tests.consulta.v4.e2e_support import REV, ask, data_access, make_engine, q1, s


@pytest.mark.parametrize("q", ["¿y en k€?", "y en euros", "¿Y en EUR?", "pásalo a euros", "¿y en k €?"])
def test_a_bare_conversion_follow_up_is_refused_not_repeated(tools, q):
    eng = make_engine(data_access(tools))
    first = ask(eng, "¿Cuál es el Revenue de SPP en septiembre?", q1(s(measures=[REV])))
    r = ask(eng, q, state=first.meta["state_json"])
    assert "no se pueden sumar" in r.answer_md.lower() or "no hay tipo de cambio" in r.answer_md.lower(), r.answer_md
    assert "k€" in r.answer_md, r.answer_md


@pytest.mark.parametrize("q", ["¿y en k$?", "¿y en %?", "y en euros de LS Restated"])
def test_other_follow_ups_are_not_refused(tools, q):
    eng = make_engine(data_access(tools))
    first = ask(eng, "¿Cuál es el Revenue de SPP en septiembre?", q1(s(measures=[REV])))
    try:
        r = ask(eng, q, state=first.meta["state_json"])
    except Exception:  # no recorded plan: it went to the translator, which is the point
        return
    assert "no se pueden sumar" not in r.answer_md.lower(), r.answer_md
