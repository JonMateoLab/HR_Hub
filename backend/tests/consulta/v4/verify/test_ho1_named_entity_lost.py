"""Hold-out ENTITY-DROP (ISSUE-092): the verifier rejects a plan that answers with figures after the question named an entity
the close does not have (HN-4). Honest-no / clarify / definition are the only outputs that may leave it unused."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.qpl import ValidationContext
from app.agents.consulta.v4.verify.checks import vc03
from tests.consulta.v4.verify._fakes import Env, query, step


def _codes(fs):
    return [f.code for f in fs]


def _env(plan, names):
    return Env(plan=plan, ctx=ValidationContext(level="bound", provenance=frozenset(), unknown_entities=tuple(names)))


@pytest.mark.parametrize("output", ["valor", "ranking", "composicion"])
@pytest.mark.parametrize("names", [("ZZ",), ("Zorglub Industries",)])
def test_a_data_plan_that_lost_an_unknown_name_is_rejected(output, names):
    f = vc03(_env(query(step(output=output)), names).input())
    assert "named_entity_lost" in _codes(f), f


def test_without_an_unknown_name_nothing_changes():
    assert "named_entity_lost" not in _codes(vc03(_env(query(step()), ()).input()))
