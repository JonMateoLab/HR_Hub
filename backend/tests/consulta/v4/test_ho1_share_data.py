"""Hold-out SHARE on the REAL close (ISSUE-094): the weight of a client / a set is a share of the close, never 100 %."""

from __future__ import annotations

import re

import pytest

from tests.consulta.v4.e2e_support import REV, ask, data_access, make_engine, mention, q1, s

pytestmark = pytest.mark.data
OK = ("verified", "verified_with_assumption")


@pytest.mark.parametrize(("q", "who"), [("¿cuánto pesa Airbus en el revenue?", "AIRBUS"), ("¿qué % del revenue es Top Client?", "Top Client")])
def test_the_weight_is_a_share_of_the_whole_close(real_tools, q, who):
    eng = make_engine(data_access(real_tools))
    ms = [m for m in __import__("app.agents.consulta.v4.resolve.mentions", fromlist=["resolve"]).resolve(
        __import__("app.agents.consulta.v4.ingress.normalize", fromlist=["normalize"]).normalize(q, eng.lexicon()), eng.lexicon()).mentions
        if m.type in ("client", "set", "dim_value")]
    r = ask(eng, q, q1(s("composicion", measures=[REV], perimeter=mention(ms[0].id))))
    assert r.meta["outcome"] in OK and r.verified, r.answer_md
    assert who in r.answer_md and "todo el cierre" in r.answer_md, r.answer_md
    pct = [float(x.replace(",", ".")) for x in re.findall(r"\((\d+,\d+) %\)", r.answer_md)]
    assert pct and max(pct) < 100.0, r.answer_md
