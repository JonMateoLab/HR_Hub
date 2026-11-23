"""Decisión del controller 2026-11-03 end to end on the synthetic close (invented names; every figure from the engine): a follow-up
that could keep or drop the user's earlier exclusions is ASKED about, with both readings as options, no model call, no
figure and never `verified`; the pick («la 1», «la segunda», the option named) answers it with the engine's figure."""

from __future__ import annotations

from tests.consulta.v4.e2e_support import REV, ask, data_access, make_engine, mention, q1, s

OK = ("verified", "verified_with_assumption")
NO_TOP = {"op": "not", "arg": mention("m2"), "within": {"op": "all"}}  # «sin contar Top Client»


def _follow(eng, prev, text):
    n = len(eng.translator.calls)
    r = ask(eng, text, state=prev.meta["state_json"])
    assert len(eng.translator.calls) == n, ("no LLM call", text)
    return r


def _seed_total(tools):
    """Revenue of the whole close without Top Client (1.350 k$ in the synthetic close; 2.350 with it)."""
    eng = make_engine(data_access(tools))
    r = ask(eng, "Revenue sin contar Top Client", q1(s(measures=[REV], perimeter=NO_TOP)))
    assert r.meta["outcome"] in OK, r.answer_md
    return eng, r


THRESH = "¿Y quitando los clientes de menos de 100 k$ de revenue?"


def _opts(r):
    return [o["id"] for o in r.meta["clarify_options"]]


# ---------------------------------------------------------------- case A
def test_a_threshold_after_an_exclusion_is_asked_not_answered(tools):
    eng, r = _seed_total(tools)
    r = _follow(eng, r, THRESH)
    assert r.meta["outcome"] == "clarify" and not r.verified and r.meta["path"] == "recognizer"
    assert _opts(r) == ["acumulado", "completo"]
    assert "manteniendo fuera a Top Client" in r.answer_md and "o sobre todo el cierre" in r.answer_md
    assert "1.350" not in r.answer_md and "2.350" not in r.answer_md


def test_a_pick_option_1_is_the_cumulative_figure(tools):
    eng, r = _seed_total(tools)
    r = _follow(eng, r, THRESH)
    r = _follow(eng, r, "La 1")
    assert r.meta["path"] == "pending" and r.meta["outcome"] in OK, r.answer_md
    assert "1.350" in r.answer_md and "2.350" not in r.answer_md


def test_a_pick_option_2_by_name_is_the_figure_over_the_base_perimeter(tools):
    eng, r = _seed_total(tools)
    r = _follow(eng, r, THRESH)
    r = _follow(eng, r, "Sobre el perímetro completo")
    assert r.meta["path"] == "pending" and r.meta["outcome"] in OK, r.answer_md
    assert "2.350" in r.answer_md and "1.350" not in r.answer_md


def test_a_threshold_with_no_prior_exclusion_answers_directly(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "Revenue de LS", q1(s(measures=[REV], perimeter=mention("m2"))))
    r = _follow(eng, r, THRESH)
    assert r.meta["outcome"] in OK and r.meta["path"] == "recognizer" and "800" in r.answer_md, r.answer_md


# ---------------------------------------------------------------- case B
def _seed_ranking(tools):
    eng = make_engine(data_access(tools))
    plan = q1(s("ranking", measures=[REV], perimeter=NO_TOP, group_by=[{"kind": "dim", "name": "Cluster"}],
                order={"by": REV, "dir": "desc"}, limit=3))  # fmt: skip
    r = ask(eng, "Los tres clusters con más revenue, sin contar Top Client", plan)
    assert r.meta["outcome"] in OK, r.answer_md
    return eng, r


def test_a_correction_to_the_excluded_members_dimension_is_asked(tools):
    eng, r = _seed_ranking(tools)
    r = _follow(eng, r, "No, por Sub-CG.")
    assert r.meta["outcome"] == "clarify" and not r.verified and _opts(r) == ["mantener", "todos"]
    assert "Por Sub-CG, ¿sigo sin contar Top Client?" in r.answer_md


def test_pick_1_keeps_the_exclusion_and_pick_2_lists_all_values(tools):
    eng, r = _seed_ranking(tools)
    asked = _follow(eng, r, "No, por Sub-CG.")
    keep = _follow(eng, asked, "La 1")
    assert keep.meta["outcome"] in OK and "I&S" in keep.answer_md and "Top Client" not in keep.answer_md.split("Perímetro")[0]
    allv = _follow(eng, asked, "La segunda")
    assert allv.meta["outcome"] in OK and "Top Client" in allv.answer_md.split("Perímetro")[0]


def test_a_second_regroup_while_the_question_is_open_is_a_fresh_clarify_not_a_pick_or_a_crash(tools):
    eng, r = _seed_ranking(tools)
    asked = _follow(eng, r, "No, por Sub-CG.")
    n = len(eng.translator.calls)  # «bloque» has no axis in the reader: the translator plans the regroup, the engine asks
    block = {"type": "patch", "ops": [{"op": "set_group_by", "group_by": [{"kind": "set", "name": "responsable_block"}]}]}
    again = ask(eng, "¿Y por bloque?", block, state=asked.meta["state_json"])
    assert len(eng.translator.calls) == n + 1
    assert again.meta["outcome"] == "clarify" and not again.verified and _opts(again) == ["mantener", "todos"]
    assert "Por bloque, ¿sigo sin contar Top Client?" in again.answer_md
    picked = _follow(eng, again, "La 1")  # the fresh question is answerable: it carries the NEW axis
    assert picked.meta["path"] == "pending" and picked.meta["outcome"] != "clarify", picked.answer_md


def test_an_unrelated_axis_keeps_the_exclusion_without_asking(tools):
    eng, r = _seed_ranking(tools)
    r = _follow(eng, r, "¿Y por Service Group?")
    assert r.meta["outcome"] in OK, r.answer_md
    assert "Top Client" in r.answer_md  # the perimeter still says it is without Top Client


def test_with_no_exclusion_the_same_correction_is_never_asked(tools):
    eng = make_engine(data_access(tools))
    plan = q1(s("ranking", measures=[REV], perimeter={"op": "all"}, group_by=[{"kind": "dim", "name": "Cluster"}],
                order={"by": REV, "dir": "desc"}, limit=3))  # fmt: skip
    r = ask(eng, "Los tres clusters con más revenue", plan)
    r = _follow(eng, r, "¿Y por Sub-CG?")
    assert r.meta["outcome"] in OK and "sigo sin contar" not in r.answer_md
