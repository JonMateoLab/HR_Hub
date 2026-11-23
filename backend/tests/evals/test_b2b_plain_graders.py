"""B2B is book to bill, a NUMBER (controller 2026-11-16, ISSUE-181): every eval grader recognises «0,45» and never softens a wrong value.

Golden (G30 expects the plain number, no «x» token), bank (the oracle forms of a B2B), qset2 / cset / qset4 (a plain token against a B2B
`ratio` figure is judged at the precision it prints). Right value passes in the plain form; a wrong value fails in every form. Synthetic
items and answers only; the qset graders live in evals-local (not in git) and skip when absent."""

from __future__ import annotations

from types import ModuleType, SimpleNamespace
from typing import Any

import pytest

from evals.consulta import golden as GD
from evals.consulta.bank import grade as BG
from tests.evals.test_gate_h4 import _load


# ------------------------------------------------------------------------------------------------------------ golden
def _res(md: str) -> Any:
    return SimpleNamespace(answer_md=md, verified=True, error=None, meta={}, components=[])


G30 = GD.Case(30, "¿Qué cuentas Top Client tienen un B2B por debajo de 0,5?", ["3", "9", "0,33", "0,41"], [], ["ACME"], group="new")


def test_golden_g30_accepts_the_plain_number_and_rejects_a_wrong_one():
    ok = "3 de 9 cuentas con B2B < 0,50: ACME 0,33; otra 0,41."
    assert GD.grade(G30, _res(ok))["pass"]
    assert GD.grade(G30, _res(ok.replace("0,33", "0,34")))["pass"] is False  # a wrong figure is still wrong
    assert GD.grade(G30, _res("3 de 9: ACME 33,00 %; otra 41,00 %."))["pass"] is False  # a % is not the number
    legacy = GD.Case(30, G30.question, G30.expected, [], ["ACME"], group="new", plain=True)
    assert GD.grade(legacy, _res(ok))["pass"]
    assert GD.grade(legacy, _res(ok.replace("0,33;", "0,33x;")))["pass"] is False  # the legacy «x» display is rejected
    assert GD.grade(legacy, _res(ok.replace("0,33;", "0,33 %;")))["pass"] is False


def test_golden_version_is_bumped():
    assert GD.GRADER_VERSION.startswith("golden-ho6.5")


# -------------------------------------------------------------------------------------------------------------- bank
def _bank(md: str, value: float = 0.4543) -> str:
    case = {"id": "T", "persona": "p", "type": "valor", "question": "B2B de SPP", "spec": {"output": "scalar", "metrics": ["B2B"]}}
    oracle = {"kind": "scalar", "ok": True, "units": {"B2B": "ratio"}, "scalar": {"B2B": value}}
    return BG.grade_case(case, oracle, {"answer_md": md, "verified": True, "components": [], "plan": {}}, [])["grade"]


def test_bank_accepts_the_plain_b2b_and_rejects_a_wrong_one():
    assert _bank("El B2B de SPP es 0,45.") == "CORRECT"
    assert _bank("El B2B de SPP es 0,54.") != "CORRECT"
    assert _bank("El B2B de SPP es 45,43 %.") != "CORRECT"  # legacy forms are rejected (ho6.4)
    assert _bank("El B2B de SPP es 0,45x.") != "CORRECT"
    assert _bank("El B2B de SPP es 1,05.", 1.0510) == "CORRECT"


def test_bank_accepts_a_plain_b2b_deviation():
    case = {"id": "T", "persona": "p", "type": "valor", "question": "B2B vs plan", "spec": {"output": "scalar", "metrics": ["B2B B/(W) Plan"]}}
    oracle = {"kind": "scalar", "ok": True, "units": {"B2B B/(W) Plan": "ratio"}, "scalar": {"B2B B/(W) Plan": -0.1203}}
    row = lambda md: {"answer_md": md, "verified": True, "components": [], "plan": {}}  # noqa: E731
    assert BG.grade_case(case, oracle, row("El B2B está −0,12 frente al plan."), [])["grade"] == "CORRECT"
    assert BG.grade_case(case, oracle, row("El B2B está −0,21 frente al plan."), [])["grade"] != "CORRECT"


def test_bank_version_is_bumped():
    assert BG.GRADER_VERSION == "bank-ho6.4"


# ------------------------------------------------------------------------------------- qset2 / cset / qset4 (local)
def _mod(env: str, rel: str) -> ModuleType:
    return _load(env, rel)


GRADERS = [("QSET2", "qset2/grade_qset2.py", "qset2-ho5.3"), ("QSET4", "qset4/grade_qset4.py", "qset4-3"), ("CSET", "cset/grade_cset.py", "qset2-ho5.3+cset")]


def _turn(label: str, value: float) -> dict[str, Any]:
    return {"q": "b2b?", "behavior": "answer", "figures": [{"label": label, "value": value, "unit": "ratio", "alts": [value * 100], "tol": 0.006, "dec": 2}],
            "entities": [], "must_mention": [], "must_mention_any": [], "must_not": [], "must_not_figures": [], "expect_chart": False}  # fmt: skip


def _verdict(m: ModuleType, turn: dict[str, Any], md: str) -> str:
    return m.verdict(turn, {"answer_md": md, "verified": True, "meta": {}})[0]


@pytest.mark.parametrize(("env", "rel", "version"), GRADERS)
def test_local_graders_read_b2b_as_a_plain_number_and_judge_it_as_printed(env, rel, version):
    m = _mod(f"B2B_{env}_GRADER", rel)
    assert m.GRADER_VERSION == version
    t = _turn("B2B", 0.4543)
    assert _verdict(m, t, "El B2B total de SPP es 0,45.") == "CORRECT"
    assert _verdict(m, t, "El B2B total de SPP es 0,45x.") == "WRONG-VERIFIED"  # legacy forms are rejected (b2b-2)
    assert _verdict(m, t, "El B2B total de SPP es 45,43 %.") == "WRONG-VERIFIED"
    assert _verdict(m, t, "El B2B total de SPP es 0,4543.") == "CORRECT"
    assert _verdict(m, t, "El B2B total de SPP es 0,46.") == "WRONG-VERIFIED"  # displayed 0,45: 0,46 used to pass inside tol 0,006
    assert _verdict(m, t, "El B2B total de SPP es 0,54.") == "WRONG-VERIFIED"
    big = _turn("GRIFOLS S.A. B2B", 22.2114)
    assert _verdict(m, big, "El B2B de Grifols es 22,21.") == "CORRECT"
    assert _verdict(m, big, "El B2B de Grifols es 22,27.") == "WRONG-VERIFIED"
    assert _verdict(m, _turn("PORTUGAL B2B", 1.0783), "El B2B de Portugal es 1,08.") == "CORRECT"
    assert _verdict(m, _turn("PORTUGAL B2B", 1.0783), "El B2B de Portugal es 1.") == "WRONG-VERIFIED"  # never looser than the item


@pytest.mark.parametrize(("env", "rel", "version"), GRADERS)
def test_other_ratios_keep_their_tolerance(env, rel, version):
    m = _mod(f"B2B_{env}_GRADER", rel)
    t = _turn("A&D", 1.7599)
    t["figures"][0]["tol"] = 0.011
    assert _verdict(m, t, "A&D 1,77") == "CORRECT"  # not a B2B figure: unchanged
