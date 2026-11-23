"""Consulta tools on the REAL Sep FY27 load (PRD §9 figures). Skips with an explicit reason without ../sources.

TRACE: REQ FR-11 (TDS §7); PRD §9 (Revenue 68.491,32; Missing Rev CON 739,70; backlog CGS 142.857,93)
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.data


def test_prd_headline_figures(real_tools):
    k = real_tools.call(
        "get_kpis", kpis=["Revenue", "Revenue B/(W) Plan", "Sales B/(W) Plan", "Missing Revenues"]
    )["kpis"]
    assert k["Revenue"] == {"value": 68491.32, "unit": "k$", "display": "68.491,32 k$"}
    assert k["Revenue B/(W) Plan"]["value"] == -5372.28
    assert k["Missing Revenues"]["value"] == 1253.61


def test_missing_rev_con(real_tools):
    r = real_tools.call("get_kpis", filters={"Service Group": "CON"}, kpis=["Missing Revenues"])
    assert r["kpis"]["Missing Revenues"]["value"] == 739.70 and r["kpis"]["Missing Revenues"]["unit"] == "k$"


def test_backlog_cgs_matches_the_view(real_tools):
    k = real_tools.call("get_kpis", filters={"Sub-CG": "CGS"}, kpis=["Total Backlog"])
    assert k["kpis"]["Total Backlog"]["value"] == 142857.93


def test_tools_agree_with_the_portal_view(real_tools):
    v = real_tools.call("get_view", view_id="sub-cg")
    by = {c["label"]: c["kpis"]["Revenue"]["value"] for c in v["children"]}
    g = real_tools.call("get_kpis", group_by="Sub-CG", kpis=["Revenue"])
    for row in g["rows"]:
        lab = row["group"]["Sub-CG"]
        if lab in by:
            assert row["kpis"]["Revenue"]["value"] == by[lab], lab


def test_non_additive_refused_on_real_data(real_tools):
    assert "REHUSADO" in real_tools.call("get_kpis", kpis=["Total CCI % Backlog"])["error"]


def test_client_alias_on_real_data(real_tools):
    a = real_tools.call("get_kpis", filters={"cliente": "El Corte Inglés"}, kpis=["Revenue"])
    b = real_tools.call("get_kpis", filters={"cliente": "CORTE INGLES S.A., E"}, kpis=["Revenue"])
    assert a["kpis"] == b["kpis"] and a["kpis"]["Revenue"]["value"] > 0
