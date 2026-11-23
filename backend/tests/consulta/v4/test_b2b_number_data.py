"""ISSUE-181 (controller 2026-11-16): B2B is book to bill, a NUMBER. On the real Sep FY27 close a Consulta answer shows «0,45», not
«0,45x» nor «45,43 %»; its deviation vs plan is the difference of two numbers («−0,12», no unit)."""

from __future__ import annotations

import re

import pytest

from tests.consulta.v4.e2e_support import CLIENT, ask, data_access, make_engine, q1, s

pytestmark = pytest.mark.data
OK = ("verified", "verified_with_assumption")
NUM = re.compile(r"[+−]?\d{1,3}(?:\.\d{3})*,\d{2}")


def test_the_total_b2b_is_0_45_a_plain_number(real_tools):
    e = make_engine(data_access(real_tools))
    r = ask(e, "cual es el b2b", q1(s(measures=[{"key": "B2B"}])))
    assert r.meta["outcome"] in OK, r.answer_md
    prose = r.answer_md.split("```")[0]
    assert "0,45" in prose and "0,45x" not in prose and "45,43" not in prose, r.answer_md
    assert not re.search(r"B2B[^\n]*\d\s?(%|x\b)", prose), r.answer_md


def test_a_b2b_ranking_and_its_deviation_are_plain_numbers(real_tools):
    e = make_engine(data_access(real_tools))
    dev = {"key": "B2B", "vs": {"base": "plan", "form": "abs"}}
    plan = q1(s("ranking", measures=[{"key": "B2B"}, dev], group_by=[{"kind": "dim", "name": CLIENT}], limit=5,
                order={"by": {"key": "B2B"}, "dir": "desc"}))  # fmt: skip
    r = ask(e, "los 5 clientes con mayor b2b y su desviación frente al plan", plan)
    assert r.meta["outcome"] in OK, r.answer_md
    lines = [ln for ln in r.answer_md.split("```")[0].splitlines() if ln.startswith(("- ", "1.", "2."))]
    assert lines and all(NUM.search(ln) for ln in lines), r.answer_md
    assert not any(re.search(r"\d\s?%", ln) or re.search(r"\dx\b", ln) for ln in lines), r.answer_md
