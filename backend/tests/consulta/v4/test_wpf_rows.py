"""WP-F: `population: rows` counts the Book1 rows of a population (with and without an amount), through the repository.

Unit lane on the synthetic close (hand-counted: 8 P&L rows, one Missing Revenues row of 150); the real Sep FY27 close in
the `-m data` lane against an independent pandas count. No model is called."""

from __future__ import annotations

import re

import pytest

from app.agents.consulta.v4.compile.errors import CompileError
from app.agents.consulta.v4.qpl.schema import Query
from app.agents.diagnostico.engine import fmt_num
from tests.consulta.v4.e2e_support import CLIENT, REV, ask, data_access, make_engine, q1, s
from tests.consulta.v4.exec_support import answer, flt, query, run, step, synthetic_repo

REPO = synthetic_repo()
MR = {"key": "Missing Revenues"}


def rows_step(measure=MR, **kw):
    return step(output="conteo", measures=[measure], population="rows", **kw)


def test_rows_count_is_rows_of_the_row_type_and_rows_with_an_amount():
    _, res = run(REPO, query(rows_step()))
    sr = res.result("s1")
    assert sr.universe_total == 1 and sr.matched_total == 1  # one Missing Revenues row, with an amount (150)
    assert sr.provenance.row_types == ("Missing Revenues",)


def test_rows_count_of_a_perimeter_counts_only_its_rows():
    _, res = run(REPO, query(rows_step(REV, perimeter=flt("Sub-CG", "LS"))))
    ls = res.result("s1")
    _, every = run(REPO, query(rows_step(REV)))
    assert 0 < ls.universe_total < every.result("s1").universe_total
    assert every.result("s1").universe_total == 8


def test_rows_union_counts_a_row_in_both_sides_once():
    df = REPO.get_fact()
    pl = df[df["B"] == "MMB"]
    clients = sorted(pl[pl["Sub-CG"] == "LS"][CLIENT].dropna().unique())
    union = {"op": "union", "args": [flt("Sub-CG", "LS"), flt(CLIENT, *clients)]}
    _, res = run(REPO, query(rows_step(REV, perimeter=union)))
    want = int(
        ((pl["Sub-CG"] == "LS") | pl[CLIENT].isin(clients)).sum()
    )  # pandas: a row of both sides is one row
    both = int(((pl["Sub-CG"] == "LS") & pl[CLIENT].isin(clients)).sum())
    assert both > 0 and res.result("s1").universe_total == want


def test_rows_with_a_condition_or_an_axis_is_refused_not_miscounted():
    cond = {"op": "cmp", "measure": MR, "cmp": ">", "threshold": {"value": 0.0}}
    with pytest.raises(CompileError):
        run(REPO, query(rows_step(condition=cond)))
    with pytest.raises(CompileError):
        run(REPO, query(rows_step(group_by=[{"kind": "dim", "name": "Sub-CG"}])))


def test_rows_answer_names_both_counts_and_the_amount_they_make_up():
    od, _ = answer(REPO, query(rows_step()))
    shown = {f.display for f in od.facts}
    assert {"1", "150,00 k$"} <= shown  # the one Missing Revenues row, and the amount it composes
    assert any("Missing Revenues" in t for t in od.labels.values())
    assert all(
        f.provenance.request_hashes for f in od.facts
    )  # traceable: every count names the request behind it


def test_the_question_is_answered_end_to_end_and_verified(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "en cuantas filas se compone el missing rev?", q1(rows_step()))
    assert r.meta["outcome"] in ("verified", "verified_with_assumption"), (
        r.answer_md,
        r.meta.get("verifier"),
    )
    assert (
        re.search(r"\b1 filas con importe de 1 filas\b", r.answer_md) and "filas" in r.answer_md and "Missing Revenues" in r.answer_md
    )
    assert "grupos" not in r.answer_md
    Query.model_validate(r.meta["state_json"]["focus"]["query"])


def test_rows_of_a_measure_with_two_row_types_stays_refused(tools):
    eng = make_engine(data_access(tools))
    plan = q1(s("conteo", measures=[{"key": "Revenue"}, MR], population="rows"))
    r = ask(eng, "en cuantas filas de revenue y missing rev?", plan)
    assert r.meta["outcome"] == "failed" and not r.verified


@pytest.mark.data
def test_real_close_counts_match_an_independent_pandas_count(real_tools):
    eng = make_engine(data_access(real_tools))
    df = eng.data.state.repo.get_fact() if hasattr(eng.data, "state") else None
    assert df is not None
    mr = df[df["B"] == "Missing Revenues"]["Missing Revenues"]
    want_all, want_amount = len(mr), int((mr.notna() & (mr != 0)).sum())
    r = ask(eng, "en cuantas filas se compone el missing rev?", q1(rows_step()))
    assert r.meta["outcome"] in ("verified", "verified_with_assumption"), r.answer_md
    assert f"{want_amount} filas con importe de {want_all} filas" in r.answer_md, r.answer_md
    total = fmt_num(float(mr.sum()), 2)
    assert f"{total} k$" in r.answer_md, (
        r.answer_md
    )  # the amount those rows compose is shown next to the counts


# ---------------------------------------------------------------- «Va mejor» for the side with MORE Missing Revenues
def _cmp(measure, winner):
    sides = {"perimeters": [flt("Sub-CG", "LS"), flt("Sub-CG", "Top Client")], "winner": winner}
    return query(step(output="comparar", measures=[measure], sides=sides))


def _verdict(od):
    return next((b for b in od.body if b.template in ("comparar.better", "comparar.worse")), None)


def test_the_side_with_more_missing_revenues_goes_worse_not_better():
    od, res = answer(REPO, _cmp(MR, "max"))
    cells = {s.text: s.cells["Missing Revenues"].value for s in res.result("s1").sides}
    bigger = max(cells, key=lambda k: cells[k])
    v = _verdict(od)
    assert cells[bigger] > 0 and v is not None
    assert v.template == "comparar.worse" and od.labels[v.slots["ganador"]] == bigger


def test_the_side_with_less_missing_revenues_goes_better():
    od, res = answer(REPO, _cmp(MR, "min"))
    cells = {s.text: s.cells["Missing Revenues"].value for s in res.result("s1").sides}
    smaller = min(cells, key=lambda k: cells[k])
    v = _verdict(od)
    assert v is not None and v.template == "comparar.better" and od.labels[v.slots["ganador"]] == smaller


def test_a_measure_where_more_is_better_keeps_its_wording():
    od, _ = answer(REPO, _cmp(REV, "max"))
    assert _verdict(od).template == "comparar.better"


# ---------------------------------------------------------------- «Total de los N» of a list
def _ranking(measure, **kw):
    return query(
        step(output="ranking", measures=[measure], group_by=[{"kind": "dim", "name": "Sub-CG"}], **kw)
    )


def _total(od):
    s = next((b for b in od.body if b.template == "ranking.total"), None)
    return None if s is None else next(f for f in od.facts if f.id == s.slots["F_valor"])


def test_ranking_of_an_amount_states_the_total_of_the_rows_shown():
    od, res = answer(REPO, _ranking(REV))
    rows = res.result("s1").rows
    f = _total(od)
    assert f is not None and f.value == pytest.approx(sum(r.cells["Revenue"].value for r in rows), abs=0.005)
    assert f.provenance.request_hashes and f.unit == "k$"


def test_the_total_covers_exactly_the_rows_listed_when_the_list_is_cut():
    od, res = answer(REPO, _ranking(REV, order={"by": REV, "dir": "desc"}, limit=2))
    rows = res.result("s1").rows
    assert len(rows) == 2 and _total(od).value == pytest.approx(
        sum(r.cells["Revenue"].value for r in rows), abs=0.005
    )


def test_no_total_for_a_ratio_or_a_single_row():
    od, _ = answer(REPO, _ranking({"key": "CCI%"}))
    assert _total(od) is None
    od, _ = answer(REPO, _ranking(REV, order={"by": REV, "dir": "desc"}, limit=1))
    assert _total(od) is None


def test_the_total_passes_the_verifier_on_the_real_close(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "ranking de revenue por sub-cg", q1(_ranking_plan()))
    assert r.meta["outcome"] in ("verified", "verified_with_assumption"), (
        r.answer_md,
        r.meta.get("verifier"),
    )
    assert "Total de los" in r.answer_md


def _ranking_plan():
    return s("ranking", measures=[REV], group_by=[{"kind": "dim", "name": "Sub-CG"}])
