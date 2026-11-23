"""Decision of the controller (2026-11-05, golden G09): «sin Sub-CG asignado» is the small-accounts bucket (Sub-CG «0»), «plan» is Revenue Plan
unless Sales is named, and the answer SAYS both readings. The plan that dropped the constraint no longer verifies (VC-17)."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.ingress.normalize import normalize
from app.agents.consulta.v4.resolve.mentions import resolve
from tests.consulta.v4.e2e_support import ask, data_access, make_engine, mention, q1, s

OK = ("verified", "verified_with_assumption")
PLAN = {"key": "Revenue Plan"}
PHRASES = [
    "¿Cuántas filas hay sin Sub-CG asignado y cuánto plan suman?",
    "filas sin sub-cg asignado y su plan",
    "¿Cuánto plan hay en filas con Sub-CG sin asignar?",
    "plan de las filas con el Sub-CG no asignado",
]


def _set_id(eng, q):
    lex = eng.lexicon()
    ms = [m for m in resolve(normalize(q, lex), lex).mentions if m.type == "set"]
    assert len(ms) == 1 and ms[0].first.binding.name == "small_accounts", [(m.text, m.type) for m in ms]
    return ms[0].id


@pytest.mark.parametrize("q", PHRASES)
def test_unassigned_subcg_reads_as_the_small_accounts_bucket(tools, q):
    eng = make_engine(data_access(tools))
    _set_id(eng, q)


@pytest.mark.parametrize(
    "q", ["¿Cuánto plan suman las filas sin Sub-CG asignado?", "plan de las filas sin sub-cg asignado"]
)
def test_the_answer_says_how_unassigned_and_plan_were_read(tools, q):
    eng = make_engine(data_access(tools))
    r = ask(eng, q, q1(s(measures=[PLAN], perimeter=mention(_set_id(eng, q)))))
    assert r.meta["outcome"] in OK, r.answer_md
    assert "Sub-CG «0»" in r.answer_md and "Revenue Plan" in r.answer_md and "Sales Plan" in r.answer_md, (
        r.answer_md
    )


def test_naming_sales_changes_the_plan_reading(tools):
    eng = make_engine(data_access(tools))
    q = "¿Cuánto Sales Plan hay en filas sin Sub-CG asignado?"
    r = ask(eng, q, q1(s(measures=[{"key": "Sales Plan"}], perimeter=mention(_set_id(eng, q)))))
    assert "Leo «plan» como Revenue Plan" not in r.answer_md, r.answer_md


def test_a_plan_that_dropped_the_constraint_is_not_verified(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "Cuánto plan hay en las filas sin cluster asignado", q1(s(measures=[PLAN])))
    assert r.meta["outcome"] not in OK, r.answer_md
