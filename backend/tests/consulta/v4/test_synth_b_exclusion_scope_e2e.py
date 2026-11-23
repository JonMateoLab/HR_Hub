"""Decisión del controller 2026-11-04 (ISSUE-061, synthetic users P1 conv1 #7-8, P3 conv1 #4): when the SCOPE of an exclusion is
ambiguous the tool ASKS, the options computed by the engine (never verified, no figure in the question).

a) after a LIMITED list, «¿y sin <member>?» -> «¿Quito <member> de los N <eje> que te he mostrado, o del cierre entero?»
b) a narrowed focus + a new wider entity with an exclusion -> «¿X sin Y dentro de <foco> (como antes), o en todo <X>?»
Synthetic close (invented names)."""

from __future__ import annotations

from tests.consulta.v4.e2e_support import REV, REV_PLAN_ABS, ask, data_access, make_engine, mention, q1, s

OK = ("verified", "verified_with_assumption")
SUBCG = [{"kind": "dim", "name": "Sub-CG"}]
EXCLUDE_M1 = {"type": "patch", "ops": [{"op": "exclude", "perimeter": mention("m1")}]}


def _body(r):
    return r.answer_md.split("*Perímetro:")[0]


def _opts(r):
    return [o["id"] for o in r.meta["clarify_options"]]


def _top(tools, limit):
    eng = make_engine(data_access(tools))
    text = {2: "Los dos Sub-CG con más revenue frente al plan", 3: "Los tres Sub-CG con más revenue frente al plan"}[limit]
    r = ask(eng, text, q1(s("ranking", measures=[REV, REV_PLAN_ABS], group_by=SUBCG,
                            order={"by": REV, "dir": "desc"}, limit=limit)))  # fmt: skip
    assert r.meta["outcome"] in OK, r.answer_md
    return eng, r


def _pick(eng, prev, text):
    r = ask(eng, text, state=prev.meta["state_json"])
    assert r.meta["path"] == "pending" and r.meta["outcome"] in OK, r.answer_md
    return r


# ------------------------------------------------------------------ a) after a limited list
def test_without_a_shown_member_after_a_limited_list_is_asked(tools):
    eng, r = _top(tools, 2)
    r2 = ask(eng, "¿Y sin Top Client?", EXCLUDE_M1, state=r.meta["state_json"])
    assert r2.meta["outcome"] == "clarify" and not r2.verified
    assert _opts(r2) == ["mostrados", "todos"]
    assert "¿Quito Top Client de los 2 Sub-CG que te he mostrado, o del cierre entero?" in r2.answer_md
    assert "1.350" not in r2.answer_md and "800" not in r2.answer_md.split("¿Quito")[1]  # no figure in the question


def test_pick_1_removes_the_member_from_the_rows_shown(tools):
    eng, r = _top(tools, 2)
    asked = ask(eng, "¿Y sin Top Client?", EXCLUDE_M1, state=r.meta["state_json"])
    r3 = _pick(eng, asked, "La 1")
    assert "LS: 800,00 k$" in _body(r3) and "Top Client" not in _body(r3) and "I&S" not in _body(r3)


def test_pick_2_is_the_whole_close_without_the_member(tools):
    eng, r = _top(tools, 2)
    asked = ask(eng, "¿Y sin Top Client?", EXCLUDE_M1, state=r.meta["state_json"])
    r3 = _pick(eng, asked, "La segunda")
    assert "1.350,00 k$" in _body(r3) and "2.350" not in r3.answer_md  # 800 + 500 + 50 of the small accounts bucket


def test_a_member_not_among_the_shown_rows_is_answered_directly(tools):
    eng, r = _top(tools, 2)
    plan = {"type": "patch", "ops": [{"op": "exclude", "perimeter": mention("m1")}]}
    r2 = ask(eng, "¿Y sin I&S?", plan, state=r.meta["state_json"])
    assert r2.meta["outcome"] != "clarify", r2.answer_md


def test_when_the_whole_population_was_shown_the_exclusion_is_answered_directly(tools):
    eng, r = _top(tools, 3)
    r2 = ask(eng, "¿Y sin Top Client?", EXCLUDE_M1, state=r.meta["state_json"])
    assert r2.meta["outcome"] != "clarify", r2.answer_md


# ------------------------------------------------------------------ b) narrowed focus + wider entity + exclusion
NARROW = {"op": "not", "arg": mention("m2"), "within": mention("m1")}  # «Mid Market sin CLIENT-B»


def _focus_ls(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "Revenue de LS", q1(s(measures=[REV], perimeter=mention("m2"))))
    assert r.meta["outcome"] in OK and "800,00" in r.answer_md, r.answer_md
    return eng, r


def _wider(eng, r):
    plan = {"type": "patch", "ops": [{"op": "set_perimeter", "perimeter": NARROW}]}
    return ask(eng, "¿Y Mid Market sin CLIENT-B?", plan, state=r.meta["state_json"])


def test_a_wider_entity_with_an_exclusion_over_a_narrowed_focus_is_asked(tools):
    eng, r = _focus_ls(tools)
    r2 = _wider(eng, r)
    assert r2.meta["outcome"] == "clarify" and not r2.verified
    assert _opts(r2) == ["dentro", "todo"]
    assert "¿Mid Market sin CLIENT-B dentro de LS (como antes), o en todo Mid Market?" in r2.answer_md


def test_pick_1_stays_inside_the_focus_and_pick_2_is_the_wider_entity(tools):
    eng, r = _focus_ls(tools)
    asked = _wider(eng, r)
    inside = _pick(eng, asked, "La 1")
    assert "400,00" in inside.answer_md and "1.175" not in inside.answer_md
    wide = _pick(eng, asked, "La segunda")
    assert "1.175,00" in wide.answer_md


def test_an_entity_inside_the_focus_or_with_no_exclusion_keeps_today_s_behaviour(tools):
    eng, r = _focus_ls(tools)
    no_excl = ask(eng, "¿Y Mid Market?", {"type": "patch", "ops": [{"op": "set_perimeter", "perimeter": mention("m1")}]},
                  state=r.meta["state_json"])
    assert no_excl.meta["outcome"] != "clarify", no_excl.answer_md
    same_axis = ask(eng, "¿Y I&S sin CLIENT-B?", {"type": "patch", "ops": [{"op": "set_perimeter", "perimeter":
                    {"op": "not", "arg": mention("m2"), "within": mention("m1")}}]}, state=r.meta["state_json"])
    assert same_axis.meta["outcome"] != "clarify", same_axis.answer_md
