"""Round 5 (qset 2026-10-29), S190: «Sin contar pequeñas cuentas, ¿qué Sub-CG se aleja más del plan de Revenue?» was planned with
the client «0» (the bucket) AND the exclusion: «0 grupos», totals 0,00, verified.

TRACE: REQ FR-11 (TDS §7); ADR-0025; qset round 5 (S190)
"""

from __future__ import annotations

import pytest

from app.agents.consulta.v2 import perimeter as P
from app.agents.consulta.v2 import semcheck as SC
from app.agents.consulta.v2.adapter import EngineDataAccess
from app.analysis.contracts import Plan
from tests.consulta.v2_bank import ask


@pytest.fixture(scope="module")
def access(real_tools):
    return EngineDataAccess(real_tools)


def test_the_bucket_on_any_hierarchy_is_dropped_when_the_question_excludes_it():
    f = {"Master Client Level 1 Name": "0", "Sub-CG": "LS"}
    assert P.drop_small_accounts_filter(f) == {"Sub-CG": "LS"}
    assert P.drop_small_accounts_filter({"Master Client Level 1 Name": "Not Assigned"}) == {}


def test_verifier_rejects_the_bucket_filter_and_the_empty_list():
    plan = Plan.model_validate({"intent": "detalle", "metrics": ["Revenue"], "group_by": ["Sub-CG"],
                                "perimeter": {"filters": {"Master Client Level 1 Name": "0"}, "excludes_small": True}})  # fmt: skip
    q = "Sin contar pequeñas cuentas, ¿qué Sub-CG se aleja más del plan de Revenue?"
    assert SC.small_perimeter_reasons(q, plan, "Detalle por Sub-CG (0 grupos; Revenue en la tabla): . Total: Revenue 0,00 k$.")
    ok = plan.model_copy(update={"perimeter": plan.perimeter.model_copy(update={"filters": {}})})
    assert SC.small_perimeter_reasons(q, ok, "LS lidera") == []


@pytest.mark.data
def test_s190_the_worst_sub_cg_without_small_accounts_is_ls(access, tmp_path):
    q = "Sin contar pequeñas cuentas, ¿qué Sub-CG se aleja más del plan de Revenue?"
    bad = {"intent": "detalle", "metrics": ["Revenue", "Revenue Plan", "Revenue B/(W) Plan"], "group_by": ["Sub-CG"],
           "perimeter": {"filters": {"Master Client Level 1 Name": "0"}, "excludes_small": True}}  # fmt: skip
    res, _ = ask(q, access, tmp_path, bad)
    assert res.verified and "0 grupos" not in res.answer_md and "LS" in res.answer_md, res.answer_md
