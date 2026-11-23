"""Hold-out FU-BIND (promotion v4p): a follow-up must bind to the right element of what is in focus (a row of the list shown, the
perimeter, the measure) and never fall to a planner that has to re-derive the reference. Classes:
  ROW      «¿por qué?» after a list (the head row, the answer to «cuál va peor»), «el mejor, su CCI%», «el peor cliente de ese Sub-CG»;
  PERIM    «¿y Sales con ese mismo perímetro?» (the perimeter stays, only the measure changes);
  ROWS     «los tres juntos» (the shown rows as ONE perimeter, a ratio recomputed over their union, not added);
  EXCLUDE  «sin el 0» (the small-accounts bucket named by its code).
Synthetic close (invented names / figures); every answer is the engine's, no model call."""

from __future__ import annotations

import pytest

from tests.consulta.v4.e2e_support import REV, REV_PLAN_ABS, ask, data_access, make_engine, mention, q1, s

OK = ("verified", "verified_with_assumption")
ORDER = {"by": REV_PLAN_ABS, "dir": "asc"}


@pytest.fixture()
def listed(tools):
    """Sub-CG list worst first by Revenue vs plan: LS (-200), I&S (+50), Top Client (+100)."""
    eng = make_engine(data_access(tools))
    r = ask(
        eng,
        "Revenue por Sub-CG frente al plan",
        q1(s("ranking", measures=[REV, REV_PLAN_ABS], group_by=[{"kind": "dim", "name": "Sub-CG"}], order=ORDER, limit=5)),
    )
    assert r.meta["outcome"] in OK and "LS" in r.answer_md, r.answer_md
    return eng, r


@pytest.fixture()
def led(tools):
    """The same list cut to its two worst rows (the answer to «¿qué Sub-CG va peor?»): LS leads."""
    eng = make_engine(data_access(tools))
    r = ask(
        eng,
        "Los dos Sub-CG con peor Revenue frente al plan",
        q1(s("ranking", measures=[REV, REV_PLAN_ABS], group_by=[{"kind": "dim", "name": "Sub-CG"}], order=ORDER, limit=2)),
    )
    assert r.meta["outcome"] in OK and "LS" in r.answer_md and "Top Client" not in r.answer_md, r.answer_md
    return eng, r


@pytest.fixture()
def one_group(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "Revenue de LS frente al plan", q1(s(measures=[REV, REV_PLAN_ABS], perimeter=mention("m2"))))
    assert r.meta["outcome"] in OK, r.answer_md
    return eng, r


def follow(chain, text):
    eng, prev = chain
    calls = len(eng.translator.calls)
    r = ask(eng, text, state=prev.meta["state_json"])
    assert len(eng.translator.calls) == calls, ("the translator was asked", text, r.answer_md)
    assert r.meta["path"] == "recognizer", (text, r.meta["path"], r.answer_md)
    bad = {k: v for k, v in r.meta["verifier"]["checks"].items() if v == "fail"}
    assert r.meta["outcome"] in OK and not bad, (text, r.meta["outcome"], r.answer_md, bad)
    return r


# ---------------------------------------------------------------- ROW
@pytest.mark.parametrize("text", ["¿por qué?", "por que?", "¿y por qué?", "¿a qué se debe?"])
def test_why_after_a_list_explains_the_row_that_led_it(led, text):
    r = follow(led, text)
    assert "LS" in r.answer_md and "se explica por" in r.answer_md, r.answer_md
    assert "LS" in r.answer_md.split("se explica por")[0] and "I&S" not in r.answer_md.split("se explica por")[0], r.answer_md
    assert "primera fila" in r.answer_md or "lideraba" in r.answer_md, r.answer_md  # the pick is declared, never silent


@pytest.mark.parametrize(("text", "who"), [("¿por qué el peor?", "LS"), ("por qué el mejor", "Top Client")])
def test_why_the_worst_or_the_best_of_the_list_picks_that_row(listed, text, who):
    r = follow(listed, text)
    assert who in r.answer_md.split("se explica por")[0], r.answer_md


@pytest.mark.parametrize("text", ["vuelve al mejor: su CCI%", "el mejor, dame su CCI%", "y el mejor en CCI%"])
def test_the_best_of_the_list_with_another_measure(listed, text):
    r = follow(listed, text)
    assert "Top Client" in r.answer_md and "30,00 %" in r.answer_md, r.answer_md
    assert "LS" not in r.answer_md and "I&S" not in r.answer_md, r.answer_md


@pytest.mark.parametrize("text", ["¿y el peor cliente de ese Sub-CG?", "y el peor cliente de ese sub-cg", "¿y el mejor cliente de ese Sub-CG?"])
def test_the_worst_client_of_that_group_is_a_drill_into_the_row_that_led(led, text):
    r = follow(led, text)
    assert "LS" in r.answer_md and "CLIENT-" in r.answer_md and "Top Client" not in r.answer_md.split("*Perímetro")[0], r.answer_md


def test_a_bare_worst_that_is_the_list_own_head_goes_one_level_inside(led):
    r = follow(led, "¿y el peor?")
    assert "LS" in r.answer_md and "CLIENT-" in r.answer_md and "I&S" not in r.answer_md, r.answer_md


def test_why_after_a_complete_list_is_the_bridge_of_one_amount_not_a_menu(listed):
    r = follow(listed, "¿por qué?")
    assert "¿Qué quieres ver?" not in r.answer_md and "No puedo desglosar" not in r.answer_md, r.answer_md
    assert "LS" in r.answer_md and "Top Client" in r.answer_md, r.answer_md


# ---------------------------------------------------------------- PERIM
@pytest.mark.parametrize(
    ("text", "figure"),
    [
        ("¿y Sales con ese mismo perímetro?", "Sales"),
        ("y el CCI% de ese perímetro", "25,00 %"),
        ("¿y el CCI% en ese mismo perímetro?", "25,00 %"),
        ("y el CCI% con el mismo perímetro", "25,00 %"),
    ],
)
def test_that_same_perimeter_keeps_the_perimeter_and_changes_only_the_measure(one_group, text, figure):
    r = follow(one_group, text)
    assert figure in r.answer_md and "Sub-CG = LS" in r.answer_md, r.answer_md


# ---------------------------------------------------------------- ROWS
@pytest.mark.parametrize("text", ["¿y el CCI% de los tres juntos?", "y el CCI% de los tres en conjunto", "el CCI% de todos juntos"])
def test_the_shown_rows_together_are_one_perimeter_whose_ratio_is_recomputed(listed, text):
    r = follow(listed, text)
    assert "23,91 %" in r.answer_md, r.answer_md  # (200 + 50 + 300) / (800 + 500 + 1000), not the mean of the three margins


# ---------------------------------------------------------------- EXCLUDE
@pytest.fixture()
def whole(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "Revenue frente al plan", q1(s(measures=[REV, REV_PLAN_ABS])))
    assert r.meta["outcome"] in OK, r.answer_md
    return eng, r


@pytest.mark.parametrize("text", ["sin el 0", "¿y sin el 0?", "sin la sub-cg 0", "quita el 0", "sin el cero"])
def test_the_small_accounts_bucket_named_by_its_code_is_taken_out(whole, text):
    r = follow(whole, text)
    assert "2.300,00" in r.answer_md, r.answer_md
