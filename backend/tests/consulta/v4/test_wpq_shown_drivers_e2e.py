"""«¿Y cuánto pesa el primero…?» after a «¿por qué?»: «the first» is the first group the answer LISTED (the one that weighs
most), never the first row of the engine's alphabetical universe. The state keeps what was displayed, in display order."""

from __future__ import annotations

from tests.consulta.v4.e2e_support import ask, data_access, make_engine, mention, q1, s

SALES_PLAN = {"key": "Sales", "vs": {"base": "plan", "form": "abs"}}


def test_k48_the_shown_rows_of_a_drivers_answer_are_the_groups_it_listed_in_its_order(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "Sales de LS contra plan.", q1(s(measures=[SALES_PLAN], perimeter=mention("m2"))))
    w = ask(eng, "¿Por qué?", None, state=r.meta["state_json"])
    assert w.meta["outcome"] in ("verified", "verified_with_assumption"), w.answer_md
    drivers = [x for x in w.meta["state_json"]["results"] if x["output"] == "drivers"]
    assert drivers, w.meta["state_json"]["results"]
    listed = [ln.split(":")[0].lstrip("- ").strip() for ln in w.answer_md.splitlines() if ln.startswith("- ") and "resto" not in ln][-4:]
    keys = [row[0] for row in drivers[-1]["rows"]]
    pass
    assert 1 <= len(keys) <= 3, keys
    assert keys == [k for k in listed if k in keys], (keys, listed)


def test_k48_the_weight_of_the_first_after_a_why_is_the_first_group_listed(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "Sales de LS contra plan.", q1(s(measures=[SALES_PLAN], perimeter=mention("m2"))))
    w = ask(eng, "¿Por qué?", None, state=r.meta["state_json"])
    first = [x for x in w.meta["state_json"]["results"] if x["output"] == "drivers"][-1]["rows"][0][0]
    p = ask(eng, "¿Y cuánto pesa el primero sobre el total del cluster?", None, state=w.meta["state_json"])
    assert p.meta["path"] == "recognizer" and p.meta["outcome"] in ("verified", "verified_with_assumption"), p.answer_md
    assert "frente a plan" in p.answer_md or "B/(W)" in p.answer_md or "vs plan" in p.answer_md, p.answer_md  # the deviation
    # the weight of a group inside the deviation is its share of that deviation, never «sin cuotas» (K48#2)
    assert f"«{first}»" in p.answer_md and "de la desviación" in p.answer_md and "Sin cuotas" not in p.answer_md
    assert f"{first}: aporta" in p.answer_md
