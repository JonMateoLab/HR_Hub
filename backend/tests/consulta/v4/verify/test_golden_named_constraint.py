"""Golden G09, the verifier side (VC-17): «sin <dimensión> asignado» is a constraint the user NAMED. A plan whose perimeter does not
touch that dimension answered another question (all the close) and came out verified. It may not verify. Unit lane: typed plans,
invented dimension words where the catalog has none."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.qpl import ValidationContext
from app.agents.consulta.v4.verify.checks import run_checks
from tests.consulta.v4.verify._fakes import Env, query, step

ALL = {"op": "all"}
SMALL = {"op": "set", "name": "small_accounts", "member": None}
NOT_ASSIGNED = {"op": "set", "name": "not_assigned", "member": None}
SUBCG = {"op": "filter", "dim": "Sub-CG", "values": ["LS"]}
CLUSTER = {"op": "filter", "dim": "Cluster", "values": ["OEMs"]}


def vin(perimeter, question):
    ctx = ValidationContext(level="bound")
    i = Env(plan=query(step(perimeter=perimeter)), ctx=ctx).input()
    return type(i)(**{**i.__dict__, "question": question, "prior_turns": 0})


def fails(i):
    return [f.code for f in run_checks(i) if f.check == "VC-17" and f.kind == "fail"]


@pytest.mark.parametrize(
    "question",
    [
        "¿Cuántas filas hay sin Sub-CG asignado?",
        "Revenue de las cuentas sin sub-cg asignado",
        "¿Cuánto plan hay en filas con Sub-CG sin asignar?",
        "Revenue de lo que está sin cluster asignado",
        "¿Cuánto suma lo que tiene el Sub-CG no asignado?",
    ],
)
def test_a_dropped_named_constraint_does_not_verify(question):
    assert fails(vin(ALL, question)) == ["named_constraint_dropped"]


@pytest.mark.parametrize(
    "perimeter,question",
    [
        (SMALL, "¿Cuántas filas hay sin Sub-CG asignado?"),
        (SUBCG, "Revenue de las cuentas sin sub-cg asignado"),
        (NOT_ASSIGNED, "¿Cuánto Revenue hay sin cliente asignado?"),
        (CLUSTER, "Revenue de lo que está sin cluster asignado"),
    ],
)
def test_a_plan_that_carries_the_constraint_verifies(perimeter, question):
    assert fails(vin(perimeter, question)) == []


@pytest.mark.parametrize(
    "question",
    [
        "¿Cuánto Revenue hay en total?",
        "¿Cuántas tareas hay sin responsable asignado?",
        "Revenue sin las pequeñas cuentas",
    ],
)
def test_questions_without_a_known_dimension_constraint_are_left_alone(question):
    assert fails(vin(ALL, question)) == []
