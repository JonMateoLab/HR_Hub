"""Bank CT-09 (v4j-nightly): «Revenue incluyendo Missing Rev» is the composite measure of the catalog (`qpl/including.py`). SYNTHETIC close: MM-Cluster MM-<x>, Segment MM-PRD, classification «Accenture Edge», Sub-CG Top Client / LS / I&S / 0."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.ingress.normalize import normalize
from app.agents.consulta.v4.resolve.mentions import resolve
from tests.consulta.v4.e2e_support import REV, ask, data_access, make_engine, mention, q1, s

OK = ("verified", "verified_with_assumption")
CCI = {"key": "CCI%"}


def _ids(eng, q, *types):
    lex = eng.lexicon()
    return [m.id for m in resolve(normalize(q, lex), lex).mentions if m.type in types and not m.weak]


# ------------------------------------------------------------------------------------ CT-09: including Missing Rev
@pytest.mark.parametrize(
    "q,comp,figure",
    [
        ("Revenue incluyendo Missing Rev", REV, "Rev Total (Incl. Missing Rev)"),
        ("¿Cuánto Revenue hay con Missing Rev?", REV, "Rev Total (Incl. Missing Rev)"),
        ("Revenue de LS sumando Missing Rev", REV, "Rev Total (Incl. Missing Rev)"),
    ],
)
def test_revenue_including_missing_rev_shows_the_composite(tools, q, comp, figure):
    eng = make_engine(data_access(tools))
    ids = _ids(eng, q, "dim_value")
    per = mention(ids[0]) if ids else {"op": "all"}
    r = ask(eng, q, q1(s(measures=[REV, {"key": "Missing Revenues"}], perimeter=per)))
    assert r.meta["outcome"] in OK, r.answer_md
    assert figure in r.answer_md, r.answer_md


def test_missing_rev_alone_is_not_given_a_composite(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "Missing Rev de LS con detalle", q1(s(measures=[{"key": "Missing Revenues"}])))
    assert "Rev Total" not in r.answer_md, r.answer_md
