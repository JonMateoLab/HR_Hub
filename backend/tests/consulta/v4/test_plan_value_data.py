"""Decision of the controller (2026-11-05) on the REAL close: the plan value a ranking row and a `comparar` side show is the engine's `Revenue
Plan` for that group (never computed in the answer). Cross-checked against an independent `valor` of the same group."""

from __future__ import annotations

import re

import pytest

from tests.consulta.v4.e2e_support import (
    REV,
    REV_PLAN_ABS,
    REV_PLAN_PCT,
    ask,
    data_access,
    make_engine,
    q1,
    s,
)
from tests.consulta.v4.outputs.test_outputs import SUBCG

pytestmark = pytest.mark.data
OK = ("verified", "verified_with_assumption")
ROW = re.compile(r"^- (?P<n>.+?): (?P<act>[\d.,]+ k\$) frente a plan (?P<plan>[\d.,]+ k\$) \((?P<abs>[+−-][\d.,]+ k\$), (?P<pct>[+−-][\d.,]+ %)\)$", re.M)


def _mention_of(eng, question: str):
    from app.agents.consulta.v4.ingress.normalize import normalize
    from app.agents.consulta.v4.resolve.mentions import resolve

    lex = eng.lexicon()
    return [m.id for m in resolve(normalize(question, lex), lex).mentions if m.type in ("client", "set", "dim_value")]


def _plan_of_group(real_tools, who: str) -> str:
    """The plan the engine gives that group on its own, from an independent single-perimeter `valor`."""
    from tests.consulta.v4.e2e_support import mention

    eng = make_engine(data_access(real_tools))
    q = f"Revenue de {who} frente al plan"
    ids = _mention_of(eng, q)
    assert ids, who
    r = ask(eng, q, q1(s(measures=[REV, REV_PLAN_ABS, REV_PLAN_PCT], perimeter=mention(ids[0]))))
    m = re.search(r"frente a plan ([\d.,]+ k\$)", r.answer_md)
    assert m, r.answer_md
    return m[1]


def test_a_ranking_row_carries_the_engines_plan_value(real_tools):
    eng = make_engine(data_access(real_tools))
    r = ask(eng, "Los 3 Sub-CG con más revenue frente al plan",
            q1(s("ranking", measures=[REV, REV_PLAN_ABS, REV_PLAN_PCT], group_by=SUBCG, order={"by": REV, "dir": "desc"}, limit=3)))
    assert r.meta["outcome"] in OK and r.verified, r.answer_md
    rows = list(ROW.finditer(r.answer_md))
    assert len(rows) == 3, r.answer_md
    for m in rows:
        assert m["plan"] == _plan_of_group(real_tools, m["n"]), m.group(0)


def test_a_comparar_side_carries_the_engines_plan_value(real_tools):
    from tests.consulta.v4.e2e_support import mention

    eng = make_engine(data_access(real_tools))
    q = "compara Airbus con Amadeus en revenue frente al plan"
    ids = _mention_of(eng, q)
    assert len(ids) >= 2, ids
    r = ask(eng, q, q1(s("comparar", measures=[REV, REV_PLAN_ABS, REV_PLAN_PCT],
                         sides={"perimeters": [mention(ids[0]), mention(ids[1])], "winner": "none"})))
    assert r.meta["outcome"] in OK and r.verified, r.answer_md
    sides = list(ROW.finditer(r.answer_md))
    assert len(sides) == 2, r.answer_md
    for m, who in zip(sides, ("Airbus", "Amadeus"), strict=True):
        assert m["plan"] == _plan_of_group(real_tools, who), m.group(0)
