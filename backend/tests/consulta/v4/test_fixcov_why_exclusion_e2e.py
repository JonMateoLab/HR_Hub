"""«¿Por qué cambia tanto al quitar las pequeñas cuentas?» after «sin las pequeñas cuentas»: what moved is what was taken out,
so the answer shows that part against its plan (cset K38#4). The follow-up used to explain the deviation of the REMAINING
perimeter, which says nothing about why removing the small accounts changed the figure."""

from __future__ import annotations

from tests.consulta.v4.e2e_support import REV, REV_PLAN_ABS, ask, data_access, make_engine, mention, q1, s

OK = ("verified", "verified_with_assumption")


def test_why_it_changes_when_a_part_is_removed_shows_that_part_against_plan(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "Revenue contra plan de todo SPP", q1(s(measures=[REV, REV_PLAN_ABS], perimeter=mention("m3"))))
    r = ask(eng, "Sin las pequeñas cuentas.", state=r.meta["state_json"])
    assert r.meta["outcome"] in OK and "−50,00 k$" in r.answer_md, r.answer_md
    n = len(eng.translator.calls)
    r = ask(eng, "¿Por qué cambia tanto al quitar las pequeñas cuentas?", state=r.meta["state_json"])
    assert r.meta["path"] == "recognizer" and len(eng.translator.calls) == n, r.answer_md
    assert r.meta["outcome"] in OK, r.answer_md
    assert "pequeñas cuentas" in r.answer_md.split("Perímetro")[-1] and "Revenue Plan" in r.answer_md, r.answer_md
