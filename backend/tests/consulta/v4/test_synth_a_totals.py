"""Synthetic users (2026-11-04), ISSUE-059 / ISSUE-060 on the invented close.

059: the «Total de los N» under a list adds up the measure the list is ORDERED BY (a deviation, abs or %), never the base
measure; for a % order it adds the abs deviation, labelled; a non-additive order measure gets no total.
060: the note for the small-accounts bucket a list leaves out shows the bucket's value in the measure that is ranked."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.outputs.base import format_value
from tests.consulta.v4.exec_support import answer, query, step, synthetic_repo
from tests.consulta.v4.outputs.test_outputs import REV, REV_PLAN, REV_PLAN_PCT, SUBCG, slot_text, slots_text

REPO = synthetic_repo()


def _plan(measures, by, d="asc", **kw):
    return query(step(output="ranking", measures=measures, group_by=SUBCG, order={"by": by, "dir": d}, **kw))


def _total(od):
    s = next(
        (
            b
            for b in od.body
            if b.template.startswith("ranking.total") and b.template != "ranking.total_perimeter"
        ),
        None,
    )
    return None if s is None else (s, next(f for f in od.facts if f.id == s.slots["F_valor"]))


def _shown_dev(res):
    return sum(r.cells[next(i for i in r.cells if i != "Revenue")].value for r in res.result("s1").rows)


def test_total_under_a_list_ordered_by_the_abs_deviation_adds_the_deviation_not_revenue():
    od, res = answer(REPO, _plan([REV, REV_PLAN], REV_PLAN))
    sr = res.result("s1")
    ms = {m.label: m.id for m in sr.compiled.measures}
    dev = sum(r.cells[ms["Revenue vs plan (abs)"]].value for r in sr.rows)
    revenue = sum(r.cells[ms["Revenue"]].value for r in sr.rows)
    assert dev != pytest.approx(revenue, abs=0.01), "the synthetic close must tell the two sums apart"
    s, f = _total(od)
    assert f.value == pytest.approx(dev, abs=0.005) and f.unit == "k$"
    assert "Revenue vs plan (abs)" in slot_text(od, s)["medida"], "the total says which measure it adds"


def test_total_under_a_list_ordered_by_a_pct_adds_the_abs_deviation_labelled():
    od, res = answer(REPO, _plan([REV, REV_PLAN, REV_PLAN_PCT], REV_PLAN_PCT))
    sr = res.result("s1")
    ms = {m.label: m.id for m in sr.compiled.measures}
    dev = sum(r.cells[ms["Revenue vs plan (abs)"]].value for r in sr.rows)
    s, f = _total(od)
    assert f.value == pytest.approx(dev, abs=0.005) and f.unit == "k$"
    assert "Revenue vs plan (abs)" in slot_text(od, s)["medida"]


def test_a_list_ordered_by_a_pct_with_no_abs_deviation_to_add_shows_no_total():
    od, _ = answer(REPO, _plan([REV, REV_PLAN_PCT], REV_PLAN_PCT))
    assert _total(od) is None


def test_a_list_ordered_by_revenue_keeps_the_unlabelled_total():
    od, res = answer(REPO, _plan([REV, REV_PLAN], REV, "desc"))
    s, f = _total(od)
    assert s.template == "ranking.total"
    assert f.value == pytest.approx(
        sum(r.cells[res.result("s1").compiled.measures[0].id].value for r in res.result("s1").rows), abs=0.005
    )


def test_the_small_accounts_note_shows_the_bucket_in_the_measure_ranked():
    od, res = answer(REPO, _plan([REV, REV_PLAN], REV_PLAN))
    sr = res.result("s1")
    ex = next(e for e in sr.exclusions if e.kind == "small_accounts")
    dev_id = next(m.id for m in sr.compiled.measures if m.label == "Revenue vs plan (abs)")
    rev_id = next(m.id for m in sr.compiled.measures if m.label == "Revenue")
    assert ex.cells[dev_id].value != pytest.approx(ex.cells[rev_id].value, abs=0.01)
    que = slots_text(od, od.notes[0].slots)["que"]
    want = format_value(ex.cells[dev_id].value, "k$", signed=True)[1]
    assert want in que and "frente a plan" in que and "1 grupo" in que, que
    assert que.endswith(f": {want} frente a plan"), que  # the base amount is not what is ranked


def test_e2e_the_labelled_total_and_the_bucket_note_pass_the_verifier(tools):
    from tests.consulta.v4.e2e_support import REV_PLAN_ABS, ask, data_access, make_engine, q1, s

    eng = make_engine(data_access(tools))
    r = ask(eng, "los Sub-CG peores frente al plan", q1(s("ranking", measures=[REV, REV_PLAN_ABS], group_by=SUBCG,
                                                         order={"by": REV_PLAN_ABS, "dir": "asc"})))  # fmt: skip
    assert r.meta["outcome"] in ("verified", "verified_with_assumption"), (
        r.answer_md,
        r.meta.get("verifier"),
    )
    assert "Total de los 3, Revenue vs plan (abs): " in r.answer_md, r.answer_md
    assert (
        "Excluye la cartera de pequeñas cuentas" in r.answer_md
        and "frente a plan" in r.answer_md.split("Excluye")[1]
    )
