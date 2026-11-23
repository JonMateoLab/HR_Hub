"""g14: the Sales performance / small-accounts split is ONE figure on every surface (displayed precision).

Raw performance is -11.345,974: CG Lead headline, /alerts card + action text, close draft and Consulta's bridge must all
say -11.345,98 (app/analysis/display_precision.split_display), never -11.345,97 next to -11.345,98.

TRACE: review 2026-10-27 g14 (3); ADR-0018 amendment (display precision)
"""

from __future__ import annotations

import pytest

from app.agents.consulta.v2.adapter import EngineDataAccess
from app.analysis.analyzer import analyze
from app.analysis.contracts import Plan
from app.analysis.requester import gather
from tests.api.conftest import real_client  # noqa: F401  (session fixture on the real load)

pytestmark = pytest.mark.data

PERF = "−11.345,98 k$"
SMALL = "−29.007,56 k$"


def test_sales_performance_is_the_same_cent_on_four_surfaces(real_client, real_tools):  # noqa: F811
    page = real_client.get("/api/lenses/cg-lead").json()
    kpi = next(
        k for k in next(s for s in page["sections"] if s["id"] == "headline")["data"]["kpis"] if k.get("split")
        and k["split"]["small_accounts"]["display"] == SMALL
    )  # fmt: skip
    assert kpi["split"]["performance"]["display"] == PERF

    alerts = real_client.get("/api/alerts").json()["alerts"]
    card = next(a for a in alerts if a["id"] == "cg-lead:sales-vs-plan:Sub CG")
    assert card["value"] == card["gap_abs"] == card["split"]["performance"] == -11345.98
    assert card["value_display"] == PERF and f"gap de {PERF}" in card["action"]

    draft = real_client.get("/api/close-draft").text
    assert PERF in draft and SMALL in draft and "11.345,97" not in draft

    g = gather(Plan(intent="puente_desviacion", metrics=["Sales"]), EngineDataAccess(real_tools))
    analyze(g)
    facts = {x.label: x.display for x in g.book.facts}
    assert facts["Sales B/(W) Plan · rendimiento"] == PERF
    assert facts["Sales B/(W) Plan · pequeñas cuentas"] == SMALL
