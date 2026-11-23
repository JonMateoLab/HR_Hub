"""Hold-out COLALARGA + SMALLACC on the REAL close (ISSUE-095)."""

from __future__ import annotations

import re

import pytest

from app.agents.consulta.v4.ingress.longtail import read_long_tail
from tests.consulta.v4.e2e_support import REV, ask, data_access, make_engine, mention, q1, record, s

pytestmark = pytest.mark.data
OK = ("verified", "verified_with_assumption")
CLIENT = "Master Client Level 1 Name"


@pytest.mark.parametrize("asked", ["¿Cuántos clientes de cola larga hay en MM?", "clientes de la cola larga en Mid Market, cuántos"])
def test_the_long_tail_count_applies_the_catalog_threshold(real_tools, asked):
    from app.config_store import effective as CS

    eng = make_engine(data_access(real_tools))
    rewritten = read_long_tail(asked, CS.param("long_tail_k"))[0]
    from app.agents.consulta.v4.ingress.normalize import normalize
    from app.agents.consulta.v4.resolve.mentions import resolve

    lex = eng.lexicon()
    t = resolve(normalize(rewritten, lex), lex)
    mm = next(m.id for m in t.mentions if m.type == "set")
    plan = q1(s("conteo", population={"kind": "dim", "name": CLIENT}, perimeter=mention(mm),
                condition={"op": "cmp", "measure": REV, "cmp": "<", "threshold": {"number": "n1"}}))
    record(eng, rewritten, plan)
    r = ask(eng, asked)
    assert r.meta["outcome"] in OK, r.answer_md
    m = re.search(r"(\d+) de (\d+) clientes", r.answer_md)
    assert m and 0 < int(m.group(1)) < int(m.group(2)), r.answer_md  # a criterion WAS applied (not «N de N»)
    assert "Cola larga" in r.answer_md, r.answer_md


@pytest.mark.parametrize("q", ["revenue de las pequeñas cuentas sin cliente", "quitando las pequeñas cuentas sin cliente, el revenue", "Sub-CG 0"])
def test_small_accounts_resolve_to_the_set_in_the_real_lexicon(real_tools, q):
    from app.agents.consulta.v4.ingress.normalize import normalize
    from app.agents.consulta.v4.resolve.mentions import resolve

    lex = make_engine(data_access(real_tools)).lexicon()
    t = resolve(normalize(q, lex), lex)
    sets = [m for m in t.mentions if m.type == "set"]
    assert len(sets) == 1 and sets[0].first.binding.name == "small_accounts" and not sets[0].ambiguous, [(m.text, m.type) for m in t.mentions]
    assert not [m for m in t.mentions if m.type == "dim_value" and "pequeñ" in m.text.lower()]
