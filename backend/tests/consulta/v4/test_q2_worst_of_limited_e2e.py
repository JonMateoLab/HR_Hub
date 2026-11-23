"""Decisión del controller 2026-11-04 (qset2 C21#2): «¿y el peor?» after a LIMITED top list whose order is the opposite of the
superlative asks «¿el peor de los N que te he mostrado, o el peor de todos los X?» (each option the engine's answer).
Synthetic close (invented names); if the whole population was shown, or the superlative is the list's own, no question."""

from __future__ import annotations

from tests.consulta.v4.e2e_support import REV, REV_PLAN_ABS, ask, data_access, make_engine, q1, s

OK = ("verified", "verified_with_assumption")
SUBCG = [{"kind": "dim", "name": "Sub-CG"}]


def _follow(eng, prev, text):
    n = len(eng.translator.calls)
    r = ask(eng, text, state=prev.meta["state_json"])
    assert len(eng.translator.calls) == n, ("no LLM call", text)
    return r


def _top(tools, limit, text="Los dos Sub-CG con más revenue frente al plan"):
    eng = make_engine(data_access(tools))
    r = ask(eng, text, q1(s("ranking", measures=[REV, REV_PLAN_ABS], group_by=SUBCG,
                                                    order={"by": REV, "dir": "desc"}, limit=limit)))  # fmt: skip
    assert r.meta["outcome"] in OK, r.answer_md
    return eng, r


def _pick(word):  # what the translator plans for «y el mejor / el peor»: the row of the list, as one figure
    return {"type": "patch", "ops": [{"op": "focus", "ref": {"turn": -1, "step": "last", "select": word}},
                                     {"op": "set_group_by", "group_by": []}]}


def _rows(md):
    return [ln for ln in md.split("*Perímetro:")[0].splitlines() if ln.startswith("- ")]


def test_the_worst_after_a_limited_top_is_asked_with_both_readings(tools):
    eng, r = _top(tools, 2)
    shown = _rows(r.answer_md)
    assert len(shown) == 2
    r2 = _follow(eng, r, "¿Y el peor?")
    assert r2.meta["outcome"] == "clarify" and not r2.verified and r2.meta["path"] == "recognizer"
    assert [o["id"] for o in r2.meta["clarify_options"]] == ["mostrados", "todos"]
    assert "¿El peor de los 2 que te he mostrado, o el peor de todos los Sub-CG?" in r2.answer_md


def test_pick_1_is_the_worst_of_the_shown_rows(tools):
    eng, r = _top(tools, 2)
    last = _rows(r.answer_md)[-1].split(":")[0].lstrip("- ").strip()
    r2 = _follow(eng, _follow(eng, r, "¿Y el peor?"), "La 1")
    assert r2.meta["path"] == "pending" and r2.meta["outcome"] in OK, r2.answer_md
    assert last in r2.answer_md.split("*Perímetro:")[0]


def test_pick_2_is_the_worst_of_the_whole_population(tools):
    eng, r = _top(tools, 2)
    full = ask(eng, "Los tres Sub-CG con más revenue frente al plan", q1(s("ranking", measures=[REV, REV_PLAN_ABS], group_by=SUBCG,
                                                          order={"by": REV, "dir": "desc"}, limit=3)),
               state=r.meta["state_json"])
    worst_all = _rows(full.answer_md)[-1].split(":")[0].lstrip("- ").strip()
    r2 = _follow(eng, _follow(eng, r, "¿Y el peor?"), "La segunda")
    assert r2.meta["path"] == "pending" and r2.meta["outcome"] in OK, r2.answer_md
    assert worst_all in r2.answer_md.split("*Perímetro:")[0]
    shown_last = _rows(r.answer_md)[-1].split(":")[0].lstrip("- ").strip()
    assert worst_all != shown_last, "the synthetic close must tell the two readings apart"


def test_when_the_whole_population_was_shown_the_worst_is_answered_directly(tools):
    eng, r = _top(tools, 3, "Los tres Sub-CG con más revenue frente al plan")
    r2 = ask(eng, "¿Y el peor?", _pick("worst"), state=r.meta["state_json"])
    assert r2.meta["outcome"] != "clarify", r2.answer_md


def test_the_list_s_own_superlative_is_never_asked(tools):
    eng, r = _top(tools, 2)
    r2 = ask(eng, "¿Y el mejor?", _pick("best"), state=r.meta["state_json"])
    assert r2.meta["outcome"] != "clarify", r2.answer_md
