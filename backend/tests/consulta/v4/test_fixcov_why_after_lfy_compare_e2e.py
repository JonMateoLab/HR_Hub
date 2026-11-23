"""«¿Por qué va tan por encima del plan?» after «¿Mejor o peor que X?» and «¿Y contra el año pasado?»: the comparison in force is
against LAST YEAR (k€), and the drivers only decompose against the plan. The recogniser kept the last-year variation, the
engine refused at execution and the turn ended as an engine fault (cset K33#4); it now drives the sides against the plan."""

from __future__ import annotations

from tests.consulta.v4.e2e_support import REV, ask, data_access, make_engine, mention, q1, s

OK = ("verified", "verified_with_assumption")


def turn(eng, prev, text):
    n = len(eng.translator.calls)
    r = ask(eng, text, state=prev.meta["state_json"])
    assert len(eng.translator.calls) == n, (text, r.answer_md)
    return r


def test_the_drivers_of_a_comparison_in_last_year_are_explained_against_the_plan(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "Revenue de LS", q1(s(measures=[REV], perimeter=mention("m2"))))
    r = turn(eng, r, "¿Y comparado con el plan?")
    r = turn(eng, r, "¿Mejor o peor que I&S?")
    r = turn(eng, r, "¿Y contra el año pasado?")
    assert "año pasado" in r.answer_md, r.answer_md
    r = turn(eng, r, "¿Por qué va tan por encima del plan?")
    assert r.meta["outcome"] in OK, r.answer_md
    assert r.meta["path"] == "recognizer" and "plan" in r.answer_md, r.answer_md
