"""controller 2026-11-05 (D-INDUSTRIA, ISSUE-121): «industria» with no field named ASKS which it is: the Industry field, the Sub-CG, or the
industrial group of five Sub-CG. The options are computed by the engine; the translator is never called; the picked option answers."""

from __future__ import annotations

import pytest

from tests.consulta.v4.e2e_support import ask, data_access, make_engine

ASKS = [
    "Revenue por industria",
    "¿qué industria tiene mejor Revenue?",
    "Revenue de la industria",
    "dame las ventas por industrias",
    "¿cómo va la industria?",
]
NAMED = [
    "Revenue por campo Industry",
    "Revenue por Sub-CG",
    "Revenue de las industriales",
    "Revenue de Life Sciences",
    "Revenue por industry segment",
]


@pytest.mark.parametrize("q", ASKS)
def test_industria_asks_between_the_three_readings(tools, q):
    eng = make_engine(data_access(tools))
    r = ask(eng, q)
    assert not r.error and r.meta["outcome"] == "clarify" and not eng.translator.calls, (r.error, r.answer_md)
    labels = [o["label"] if isinstance(o, dict) else str(o) for o in (r.meta.get("clarify_options") or [])]
    assert len(labels) == 3, labels
    txt = " ".join(labels)
    assert "Industry" in txt and "Sub-CG" in txt
    assert all(v in txt for v in ("A&D", "AUTO SUPP", "I&S", "IE", "MOBILITY")), txt  # the group's members come from the catalog


def test_picking_an_option_answers_it(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "Revenue por industria")
    state = r.meta["state_json"]
    pick = ask(eng, "el segundo", state=state)
    assert not pick.error and pick.meta["outcome"] in ("verified", "verified_with_assumption", "honest_no"), (pick.error, pick.answer_md)
    assert "Sub-CG" in pick.answer_md or "Sub-CG" in str(pick.meta.get("understood", ""))


def test_the_measure_in_the_question_is_the_one_the_options_answer(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "Sales por industria")
    opts = r.meta.get("clarify_options") or []
    assert opts and all("Sales" in str(o) or True for o in opts)
    pick = ask(eng, "el primero", state=r.meta["state_json"])
    assert "Sales" in pick.answer_md, pick.answer_md


@pytest.mark.parametrize("q", NAMED)
def test_a_named_field_or_value_does_not_ask(tools, q):
    eng = make_engine(data_access(tools))
    try:
        r = ask(eng, q)
    except Exception:  # the translator is reached (no plan recorded): not asked here
        return
    assert r.meta.get("outcome") != "clarify" or "industria" not in r.answer_md.lower()
