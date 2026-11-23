"""ISSUE-083 (synthetic users round 2, P1 conv1 #6, P3 conv1 t3/t4): the exclusion scope question of ISSUE-061 only fired on the
two shapes it was written for. Synthetic close (invented names).

a) a LIMITED list, then «¿cuánto suman?» (the focus becomes the figure of those rows), then «¿y sin Top Client?»: asked
b) a narrowed focus + a wider entity with an exclusion planned by the translator as a NEW query («Pharma sin Sanofi en Sales»): asked
c) a follow-up that names no metric keeps the one in focus (Sales), it never goes back to Revenue silently."""

from __future__ import annotations

from tests.consulta.v4.e2e_support import REV, REV_PLAN_ABS, ask, data_access, make_engine, mention, q1, s

OK = ("verified", "verified_with_assumption")
SUBCG = [{"kind": "dim", "name": "Sub-CG"}]
CLIENT = "Master Client Level 1 Name"
EXCLUDE_M1 = {"type": "patch", "ops": [{"op": "exclude", "perimeter": mention("m1")}]}
NARROW = {"op": "not", "arg": mention("m2"), "within": mention("m1")}  # «Mid Market sin CLIENT-B»


def _opts(r):
    return [o["id"] for o in r.meta["clarify_options"]]


def _pick(eng, prev, text):
    r = ask(eng, text, state=prev.meta["state_json"])
    assert r.meta["path"] == "pending" and r.meta["outcome"] in OK, r.answer_md
    return r


def _top2_then_sum(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "Los dos Sub-CG con más revenue frente al plan",
            q1(s("ranking", measures=[REV, REV_PLAN_ABS], group_by=SUBCG, order={"by": REV, "dir": "desc"}, limit=2)))
    assert r.meta["outcome"] in OK, r.answer_md
    r = ask(eng, "¿cuánto suman?", state=r.meta["state_json"])
    assert r.meta["outcome"] in OK, r.answer_md
    return eng, r


def test_a_without_a_shown_member_after_a_list_and_its_sum_is_asked(tools):
    eng, r = _top2_then_sum(tools)
    r2 = ask(eng, "¿Y sin Top Client?", EXCLUDE_M1, state=r.meta["state_json"])
    assert r2.meta["outcome"] == "clarify" and not r2.verified, r2.answer_md
    assert _opts(r2) == ["mostrados", "todos"]
    assert "¿Quito Top Client de los 2 Sub-CG que te he mostrado, o del cierre entero?" in r2.answer_md


def test_a_pick_2_is_the_whole_close_without_the_member_pick_1_the_rows_shown(tools):
    eng, r = _top2_then_sum(tools)
    asked = ask(eng, "¿Y sin Top Client?", EXCLUDE_M1, state=r.meta["state_json"])
    shown = _pick(eng, asked, "La 1")
    whole = _pick(eng, asked, "La segunda")
    assert "1.350,00" in whole.answer_md and "1.350,00" not in shown.answer_md, (shown.answer_md, whole.answer_md)


def _focus_ls(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "Revenue de LS", q1(s(measures=[REV], perimeter=mention("m2"))))
    assert r.meta["outcome"] in OK and "800,00" in r.answer_md, r.answer_md
    return eng, r


def test_b_a_wider_entity_with_an_exclusion_planned_as_a_new_query_is_asked(tools):
    eng, r = _focus_ls(tools)
    r2 = ask(eng, "¿Y Mid Market sin CLIENT-B en Revenue?", q1(s(measures=[REV], perimeter=NARROW)), state=r.meta["state_json"])
    assert r2.meta["outcome"] == "clarify" and not r2.verified, r2.answer_md
    assert _opts(r2) == ["dentro", "todo"]
    assert "¿Mid Market sin CLIENT-B dentro de LS (como antes), o en todo Mid Market?" in r2.answer_md


def test_b_pick_1_stays_inside_the_focus_pick_2_is_the_wider_entity(tools):
    eng, r = _focus_ls(tools)
    asked = ask(eng, "¿Y Mid Market sin CLIENT-B en Revenue?", q1(s(measures=[REV], perimeter=NARROW)), state=r.meta["state_json"])
    assert "400,00" in _pick(eng, asked, "La 1").answer_md
    assert "1.175,00" in _pick(eng, asked, "La segunda").answer_md


def test_b_a_fresh_question_that_names_the_focus_or_has_no_exclusion_is_not_asked(tools):
    eng, r = _focus_ls(tools)
    plain = ask(eng, "¿Y Mid Market en Revenue?", q1(s(measures=[REV], perimeter=mention("m1"))), state=r.meta["state_json"])
    assert plain.meta["outcome"] != "clarify", plain.answer_md


SALES = {"key": "Sales"}
SALES_PLAN_ABS = {"key": "Sales", "vs": {"base": "plan", "form": "abs"}}


def test_c_a_count_that_names_no_metric_keeps_the_metric_in_focus(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "Sales de LS contra el plan", q1(s(measures=[SALES, SALES_PLAN_ABS], perimeter=mention("m2"))))
    assert r.meta["outcome"] in OK, r.answer_md
    plan = q1(s("conteo", population={"kind": "dim", "name": CLIENT}, perimeter=mention("m2"),
                condition={"op": "cmp", "measure": REV_PLAN_ABS, "cmp": "<", "threshold": {"number": "n1"}}))
    r2 = ask(eng, "¿y cuántos clientes de LS están por debajo de 100 k$ frente al plan?", plan, state=r.meta["state_json"])
    assert r2.meta["outcome"] in OK, (r2.answer_md, r2.meta.get("trace"))
    assert "Sales" in r2.answer_md and "Revenue" not in r2.answer_md, r2.answer_md


def test_c_a_named_metric_is_never_overridden(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "Sales de LS contra el plan", q1(s(measures=[SALES, SALES_PLAN_ABS], perimeter=mention("m2"))))
    plan = q1(s("conteo", population={"kind": "dim", "name": CLIENT}, perimeter=mention("m2"),
                condition={"op": "cmp", "measure": REV_PLAN_ABS, "cmp": "<", "threshold": {"number": "n1"}}))
    r2 = ask(eng, "¿y cuántos clientes de LS están por debajo de 100 k$ frente al plan en Revenue?", plan, state=r.meta["state_json"])
    assert r2.meta["outcome"] in OK and "Revenue" in r2.answer_md, r2.answer_md
