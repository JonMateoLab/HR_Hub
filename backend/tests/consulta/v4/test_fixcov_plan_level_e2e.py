"""«¿Y comparado con el plan?» / «con plan y desviación» ask to SEE the plan: its level next to the deviation (cset K33#1,
K44#1). The follow-up showed the real figure and the gap but never the plan figure the gap is measured from.
Synthetic close: LS Revenue 800 vs plan 1.000."""

from __future__ import annotations

from tests.consulta.v4.e2e_support import REV, ask, data_access, make_engine, mention, q1, s

OK = ("verified", "verified_with_assumption")


def test_compared_with_the_plan_shows_the_plan_figure(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "Revenue de LS", q1(s(measures=[REV], perimeter=mention("m2"))))
    n = len(eng.translator.calls)
    r = ask(eng, "¿Y comparado con el plan?", state=r.meta["state_json"])
    assert r.meta["path"] == "recognizer" and len(eng.translator.calls) == n, r.answer_md
    assert r.meta["outcome"] in OK, r.answer_md
    assert "1.000,00 k$" in r.answer_md and "−200,00 k$" in r.answer_md and "−20,00 %" in r.answer_md, r.answer_md


def test_in_a_table_with_plan_and_deviation_over_a_list_adds_the_plan_level(tools):
    """K44#1: «En tabla, con plan y desviación.» over a top list. Synthetic: Life Sciences, two clients 100 k$ under plan each."""
    eng = make_engine(data_access(tools))
    r = ask(eng, "Revenue de Life Sciences", q1(s(measures=[REV], perimeter=mention("m2"))))
    r = ask(eng, "¿y por cliente?", state=r.meta["state_json"])
    assert r.meta["outcome"] in OK, r.answer_md
    n = len(eng.translator.calls)
    r = ask(eng, "En tabla, con plan y desviación.", state=r.meta["state_json"])
    assert r.meta["path"] == "recognizer" and len(eng.translator.calls) == n, r.answer_md
    assert r.meta["outcome"] in OK, r.answer_md
    assert "Revenue Plan" in r.answer_md and "−100,00 k$" in r.answer_md, r.answer_md
