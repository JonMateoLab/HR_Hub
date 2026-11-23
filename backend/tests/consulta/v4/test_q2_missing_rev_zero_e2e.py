"""Decisión del controller 2026-11-04 (qset2 S142): a perimeter with activity in Book1 but NO entry in the Missing Revenues sheet
answers a real zero, with its reason («no hay partidas de Missing Revenues para …»), never «no tiene filas». A perimeter
with no row at all keeps the WP-H honest-no. Synthetic close: Top Client has P&L rows and no Missing Rev entry; LS has one."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.pipeline import _no_rows
from tests.consulta.v4.e2e_support import ask, data_access, make_engine, mention, q1, s
from tests.consulta.v4.exec_support import CLIENT, flt, query, run, step, synthetic_repo

MISSING = {"key": "Missing Revenues"}
OK = ("verified", "verified_with_assumption")
DISJOINT = {"op": "intersect", "args": [flt(CLIENT, "CLIENT-A"), flt(CLIENT, "CLIENT-B")]}


def test_executor_flags_a_perimeter_with_activity_and_no_missing_rev_entry():
    _ep, res = run(synthetic_repo(), query(step(measures=[MISSING], perimeter=flt("Sub-CG", "Top Client"))))
    sr = res.result("s1")
    assert sr.other_activity is True and sr.provenance.n_rows == 0
    assert not _no_rows(sr)
    assert sr.total[sr.compiled.shown[0]].value == 0.0


def test_a_perimeter_with_no_row_at_all_stays_no_rows():
    _ep, res = run(synthetic_repo(), query(step(measures=[MISSING], perimeter=DISJOINT)))
    assert _no_rows(res.result("s1"))


def test_e2e_zero_with_its_reason(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "missing rev de top client?", q1(s(measures=[MISSING], perimeter=mention("m2"))))
    assert r.meta["outcome"] in OK and r.verified, r.answer_md
    body = r.answer_md.split("*Perímetro:")[0]
    assert "Missing Revenues de Top Client: 0,00 k$." in body, body
    assert "No hay partidas de Missing Revenues para Top Client en el cierre" in body, body
    assert "(sí tiene actividad en Book1)" in body, body
    assert "no tiene filas" not in r.answer_md


def test_e2e_the_entry_that_exists_is_unchanged(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "missing rev de LS?", q1(s(measures=[MISSING], perimeter=mention("m2"))))
    assert r.meta["outcome"] in OK and "150,00 k$" in r.answer_md and "No hay partidas" not in r.answer_md


def test_e2e_no_row_at_all_keeps_the_honest_no(tools):
    eng = make_engine(data_access(tools))
    both = {"op": "intersect", "args": [mention("m2"), mention("m3")]}
    r = ask(eng, "missing rev de top client y ls a la vez?", q1(s(measures=[MISSING], perimeter=both)))
    assert r.meta["outcome"] == "honest_no" and "no tiene filas en" in r.answer_md, r.answer_md
    assert "0,00" not in r.answer_md


@pytest.mark.data
def test_data_a_sub_cg_with_book1_rows_and_no_missing_rev_entry_is_a_zero_with_its_reason(real_tools):
    """qset2 S142 on the real close: «missing rev de portugal?» (Sub-CG PORTUGAL has P&L rows, no Missing Rev entry)."""
    e = make_engine(data_access(real_tools))
    r = ask(e, "missing rev de portugal?", q1(s(measures=[MISSING], perimeter=mention("m2"))))
    assert r.meta["outcome"] in OK and r.verified, r.answer_md
    body = r.answer_md.split("*Perímetro:")[0]
    assert "0,00 k$" in body and "No hay partidas de Missing Revenues para" in body, body
    assert "(sí tiene actividad en Book1)" in body and "no tiene filas" not in r.answer_md, body
