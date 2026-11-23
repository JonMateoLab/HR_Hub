"""controller 2026-11-05, D-AMBIG (ISSUE-134), revised by D-AMBIG 2 (ISSUE-154; the answers by precedence are in
`test_ambig2_precedence_e2e.py`): a name with NO clearly usual reading (Cluster against MM-Cluster, ISSUE-096) ASKS, with each
reading as an option computed by the engine: «¿«X» como Cluster o como MM-Cluster?». Unless the question or the conversation
already fixes the dimension (a dimension word next to the name, the dimension of the focus, a pending pick, Mid Market said for
a MM-Cluster). The ask is made in the pipeline BEFORE the translator, so no seed or example moves. SYNTHETIC names
(tests/consulta/v4/hodec2_support.py): Zenith = Sub-CG and client, Omega = client and Sub-Ind, Gamma = Cluster and MM-Cluster,
Beta = client only."""

from __future__ import annotations

import re

import pytest

from app.agents.consulta.v4.translate.backends import ReplayMiss
from tests.consulta.v4.e2e_support import REV, ask, data_access, make_engine, q1, s
from tests.consulta.v4.hodec2_support import amb_tools  # noqa: F401  (fixture)

OK = ("verified", "verified_with_assumption")
PHRASINGS = ["Revenue de {n}", "¿cómo va {n}?", "dame el sales de {n}", "¿cuánto factura {n}?", "{n}"]
PAIRS = {"Gamma": ("Cluster", "MM-Cluster")}  # D-AMBIG 2: Zenith (Sub-CG / client) and Omega (client / Sub-Ind) are answered by precedence


def _labels(r):
    return [o["label"] for o in (r.meta.get("clarify_options") or [])]


def _asked(r) -> bool:
    return r.meta.get("outcome") == "clarify" and bool(re.search(r"¿«[^»]+» como ", r.answer_md))


def _not_asked(eng, question, plan=None, state=None) -> bool:
    """True when the turn went on (to the translator, a patch or an answer) instead of the dimension question."""
    try:
        r = ask(eng, question, plan, state=state)
    except ReplayMiss:
        return True  # the translator was reached: nothing asked first
    return not _asked(r)


@pytest.mark.parametrize("name", list(PAIRS))
@pytest.mark.parametrize("phrasing", PHRASINGS)
def test_a_name_in_two_dimensions_asks_before_the_translator(amb_tools, name, phrasing):  # noqa: F811
    eng = make_engine(data_access(amb_tools))
    r = ask(eng, phrasing.format(n=name))
    assert _asked(r) and not r.verified and not eng.translator.calls, (r.meta.get("outcome"), r.answer_md)
    a, b = PAIRS[name]
    q = r.answer_md.splitlines()[0]
    assert q.startswith(f"¿«{name}» como ") and q.endswith("?"), q
    assert f"como {a}" in q and f"como {b}" in q, q
    assert len(_labels(r)) == 2, _labels(r)


def test_the_exact_question_text_for_a_cluster_that_is_also_an_mm_cluster(amb_tools):  # noqa: F811
    r = ask(make_engine(data_access(amb_tools)), "Revenue de Gamma")
    assert r.answer_md.splitlines()[0] in ("¿«Gamma» como Cluster o como MM-Cluster?", "¿«Gamma» como MM-Cluster o como Cluster?")


@pytest.mark.parametrize("name", list(PAIRS))
def test_each_option_answers_its_own_reading(amb_tools, name):  # noqa: F811
    eng = make_engine(data_access(amb_tools))
    r = ask(eng, f"Revenue de {name}")
    state = r.meta["state_json"]
    figs = []
    for k in (0, 1):
        pick = ask(eng, "la primera" if k == 0 else "la segunda", state=state)
        assert pick.meta["outcome"] in OK and not eng.translator.calls, (pick.meta["outcome"], pick.answer_md)
        figs.append(pick.answer_md)
    assert figs[0] != figs[1] or name == "Gamma", figs  # two readings: two perimeters in the footer


@pytest.mark.parametrize(
    "question",
    ["Revenue del cliente Zenith", "Revenue del Sub-CG Zenith", "¿cómo va el cliente Zenith?", "Revenue del sub-ind Omega", "Revenue del cluster Gamma",
     "Revenue del MM-Cluster Gamma"],
)
def test_a_dimension_word_next_to_the_name_fixes_it_no_question(amb_tools, question):  # noqa: F811
    assert _not_asked(make_engine(data_access(amb_tools)), question)


def test_mid_market_said_fixes_a_mm_cluster_name(amb_tools):  # noqa: F811
    assert _not_asked(make_engine(data_access(amb_tools)), "Revenue de Gamma en Mid Market")


def test_a_name_in_one_dimension_is_never_asked(amb_tools):  # noqa: F811
    eng = make_engine(data_access(amb_tools))
    assert _not_asked(eng, "Revenue de Beta")


def test_the_focus_dimension_fixes_the_name(amb_tools):  # noqa: F811
    eng = make_engine(data_access(amb_tools))
    r1 = ask(eng, "Revenue por Sub-CG", q1(s("ranking", measures=[REV], group_by=[{"kind": "dim", "name": "Sub-CG"}], limit=5)))
    assert r1.meta["outcome"] in OK, r1.answer_md
    assert _not_asked(eng, "¿y Zenith?", state=r1.meta["state_json"])


def test_a_focus_in_another_dimension_does_not_fix_it(amb_tools):  # noqa: F811
    eng = make_engine(data_access(amb_tools))
    r1 = ask(eng, "Revenue por sub-ind", q1(s("ranking", measures=[REV], group_by=[{"kind": "dim", "name": "Sub-Ind"}], limit=5)))
    assert r1.meta["outcome"] in OK, r1.answer_md
    r2 = ask(eng, "¿y Gamma?", state=r1.meta["state_json"])
    assert _asked(r2), r2.answer_md


def test_a_pending_pick_is_not_asked_again(amb_tools):  # noqa: F811
    eng = make_engine(data_access(amb_tools))
    r = ask(eng, "Revenue de Gamma")
    r2 = ask(eng, "la primera", state=r.meta["state_json"])
    assert not _asked(r2) and r2.meta["outcome"] in OK, r2.answer_md


def test_the_measure_of_the_question_is_the_one_each_option_answers(amb_tools):  # noqa: F811
    eng = make_engine(data_access(amb_tools))
    r = ask(eng, "dame el sales de Gamma")
    pick = ask(eng, "la primera", state=r.meta["state_json"])
    assert "Sales" in pick.answer_md, pick.answer_md


# ---------------------------------------------------------------- the same figures: the reading is declared with a minimal note
def test_readings_with_the_same_figures_are_not_asked_and_the_reading_is_declared(amb_tools):  # noqa: F811
    from tests.consulta.v4.e2e_support import mention

    eng = make_engine(data_access(amb_tools))
    r = ask(eng, "Revenue de Sigma", q1(s(measures=[REV], perimeter=mention("m2"))))
    assert not _asked(r) and r.meta["outcome"] in OK, r.answer_md
    assert "Leído como Sub-CG Sigma; coincide con el cliente Sigma." in r.answer_md, r.answer_md


def test_readings_with_no_usual_reading_and_different_figures_still_ask(amb_tools):  # noqa: F811
    assert _asked(ask(make_engine(data_access(amb_tools)), "Revenue de Gamma"))
