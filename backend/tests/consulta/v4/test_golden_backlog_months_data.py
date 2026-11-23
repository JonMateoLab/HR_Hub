"""Decision of the controller (2026-11-05, golden G33): the months of backlog are an ESTIMATE (the FY backlog over the month's revenue), so the
answer says so: «unos 6,77 meses (backlog / revenue mensual)». Real close (data lane)."""

from __future__ import annotations

import pytest

from tests.consulta.v4.e2e_support import ask, data_access, make_engine, mention, q1, s

OK = ("verified", "verified_with_assumption")
BM = {"key": "Backlog Months"}


@pytest.mark.data
@pytest.mark.parametrize(
    "q", ["¿Cuántos meses de backlog tenemos en Top Client?", "Meses de backlog de Top Client"]
)
def test_months_of_backlog_are_said_as_an_estimate(real_tools, q):
    from app.agents.consulta.v4.ingress.normalize import normalize
    from app.agents.consulta.v4.resolve.mentions import resolve

    eng = make_engine(data_access(real_tools))
    lex = eng.lexicon()
    mid = next(m.id for m in resolve(normalize(q, lex), lex).mentions if m.type == "set")
    r = ask(eng, q, q1(s(measures=[BM], perimeter=mention(mid))))
    assert r.meta["outcome"] in OK, r.answer_md
    assert "unos " in r.answer_md and "meses (backlog / revenue mensual)" in r.answer_md, r.answer_md


@pytest.mark.data
def test_another_measure_is_not_called_an_estimate(real_tools):
    eng = make_engine(data_access(real_tools))
    r = ask(eng, "Revenue de Top Client", q1(s(measures=[{"key": "Revenue"}])))
    assert "unos " not in r.answer_md and "estim" not in r.answer_md, r.answer_md
