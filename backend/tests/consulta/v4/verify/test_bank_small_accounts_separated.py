"""Golden G12 (ISSUE-163): «¿Qué explica la desviación de Sales vs plan? Separa las pequeñas cuentas.» came back as a `drivers` over «todo menos
pequeñas cuentas»: half of the split the user asked for, verified. VC-03 `small_accounts_not_separated`: a question that asks to SEPARATE the small
accounts needs a plan that shows them (a perimeter that keeps them, or a bridge, which gives them as its own step). Unit lane, typed plans."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.qpl import ValidationContext
from app.agents.consulta.v4.verify.checks import run_checks
from tests.consulta.v4.verify._fakes import Env, query, step

ALL = {"op": "all"}
SMALL = {"op": "set", "name": "small_accounts", "member": None}
NOT_SMALL = {"op": "not", "arg": SMALL, "within": ALL}


def vin(perimeter, question, output="valor"):
    ctx = ValidationContext(level="bound")
    i = Env(plan=query(step(perimeter=perimeter, output=output)), ctx=ctx).input()
    return type(i)(**{**i.__dict__, "question": question, "prior_turns": 0})


def fails(i):
    return [f.code for f in run_checks(i) if f.check == "VC-03" and f.kind == "fail" and f.code == "small_accounts_not_separated"]


SEPARATE = [
    "¿Qué explica la desviación de Sales vs plan? Separa las pequeñas cuentas.",
    "Explícame la desviación de Revenue separando las pequeñas cuentas",
    "¿Por qué estamos bajo plan? Pon aparte las pequeñas cuentas",
    "desviación de Contract CI, las cuentas pequeñas por separado",
]


@pytest.mark.parametrize("question", SEPARATE)
def test_a_plan_that_leaves_the_small_accounts_out_does_not_answer_a_separate_them_question(question):
    assert fails(vin(NOT_SMALL, question, "drivers")) == ["small_accounts_not_separated"]


@pytest.mark.parametrize("question", SEPARATE)
@pytest.mark.parametrize("per,out", [(ALL, "puente"), (SMALL, "puente"), (ALL, "valor")])
def test_a_plan_that_shows_them_or_does_not_exclude_them_passes(question, per, out):
    assert fails(vin(per, question, out)) == []


@pytest.mark.parametrize("question", SEPARATE)
@pytest.mark.parametrize("out", ["drivers", "valor", "contribucion"])
def test_a_plan_of_the_small_accounts_alone_is_the_other_half_of_the_split(question, out):
    """v4j G12: «separa las pequeñas cuentas» answered with the drivers of the small accounts only, verified."""
    assert fails(vin(SMALL, question, out)) == ["small_accounts_not_separated"]


@pytest.mark.parametrize(
    "question",
    ["Revenue sin las pequeñas cuentas", "¿Qué explica la desviación de Sales vs plan, sin pequeñas cuentas?", "Separa por cluster el Revenue"],
)
def test_asking_to_leave_them_out_or_separating_something_else_is_left_alone(question):
    assert fails(vin(NOT_SMALL, question, "drivers")) == []
