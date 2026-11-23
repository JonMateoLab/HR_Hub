"""Consulta v2 analysis on the REAL Sep FY27 load: bridge identity, small-accounts split (K-074), composition.

TRACE: K-072, K-074; ADR-0018 amendment; ADR-0025
"""

from __future__ import annotations

import pytest

from app.agents.consulta.v2.adapter import EngineDataAccess
from app.analysis.analyzer import analyze
from app.analysis.contracts import Plan
from app.analysis.requester import gather

pytestmark = pytest.mark.data


@pytest.fixture(scope="module")
def access(real_tools):
    return EngineDataAccess(real_tools)


def test_revenue_bridge_matches_the_prd_and_splits_small_accounts(access):
    g = gather(Plan(intent="puente_desviacion", metrics=["Revenue"]), access)
    f = analyze(g)
    facts = {x.label: x for x in g.book.facts}
    assert facts["Revenue B/(W) Plan · total"].display == "−5.372,28 k$"
    assert facts["Revenue B/(W) Plan · pequeñas cuentas"].display == "−5.072,19 k$"
    assert facts["Revenue B/(W) Plan · rendimiento"].display == "−300,09 k$"
    assert [x.data["label"] for x in f if x.kind == "driver"] == [
        "CGS",
        "LS",
        "Top Client",
    ]  # K-072: CGS +2,9 M$, LS -1,2 M$, Top Client -0,6 M$
    assert f[0].data["steps"][1]["label"] == "Pequeñas cuentas (sin cliente)"


def test_sales_bridge_small_accounts_dominate(access):
    g = gather(Plan(intent="puente_desviacion", metrics=["Sales"]), access)
    analyze(g)
    facts = {x.label: x for x in g.book.facts}
    assert facts["Sales B/(W) Plan · pequeñas cuentas"].display == "−29.007,56 k$"
    assert facts["Sales B/(W) Plan · total"].value < -40000  # K-072: -40,4 M$


def test_missing_rev_composition_shares_add_up(access):
    g = gather(Plan(intent="composicion", metrics=["Missing Revenues"], group_by=["Service Group"]), access)
    f = analyze(g)[0]
    assert f.kind == "composition" and f.data["shares"]
    assert abs(sum(x["value"] for x in f.data["groups"]) - 1253.61) < 0.02


def test_excluded_footers_name_the_two_different_buckets(access):
    """g14: Sub-CG "0" (-5.072,19) is NOT the "Not Assigned" client (-5.545,28): the "0" bucket also holds named clients
    with a net +473,09 (V&A KEEPLER +651,03, METRO -168,72...). Each ranking says which one it excludes."""
    sub = analyze(
        gather(
            Plan(
                intent="ranking_desviacion", metrics=["Revenue B/(W) Plan"], group_by=["Sub-CG"], order="asc"
            ),
            access,
        )
    )
    cli = analyze(gather(Plan(intent="ranking_desviacion", metrics=["Revenue B/(W) Plan"], group_by=["Master Client Level 1 Name"], order="asc"), access))  # fmt: skip
    assert [f.data["excluded_note"] for f in sub if f.kind == "ranking"][0] == (
        "Excluye la cartera de pequeñas cuentas (Sub-CG 0): −5.072,19 k$."
    )
    assert [f.data["excluded_note"] for f in cli if f.kind == "ranking"][0] == (
        "Excluye el cliente 'Not Assigned' (filas sin cliente asignado): −5.545,28 k$."
    )


def test_sonae_whole_client_vs_top_client_perimeter(real_tools):
    """g14: -706,60 (whole Master Client) = -706,77 (Sub-CG Top Client) + 0,17 (its slice in Sub-CG "0")."""
    k, m = "Revenue B/(W) Plan", "Master Client Level 1 Name"
    whole = real_tools.call("get_kpis", filters={m: "SONAE GROUP"}, kpis=[k])["kpis"][k]["value"]
    top = real_tools.call("get_kpis", filters={m: "SONAE GROUP", "Sub-CG": "Top Client"}, kpis=[k])["kpis"][
        k
    ]["value"]
    zero = real_tools.call("get_kpis", filters={m: "SONAE GROUP", "Sub-CG": "0"}, kpis=[k])["kpis"][k][
        "value"
    ]
    assert (whole, top, zero) == (-706.60, -706.77, 0.17)
