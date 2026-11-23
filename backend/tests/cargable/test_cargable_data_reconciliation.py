"""Reconciliation of the real Detalle_Cargable (15/11/2026) against the official email HTML figures.

Skips with an explicit reason when the confidential source is missing (CARGABLE_SOURCES_DIR).
"""

from __future__ import annotations

import pytest

from app.cargable.kpis import aggregate, node_effect, with_effective_goal

pytestmark = pytest.mark.data

TOL_KUSD = 0.06  # the HTML prints $K with one decimal


@pytest.fixture(scope="module")
def real(real_load):
    return real_load


def test_extraction_shape_and_dq(real):
    assert real.manifest["as_of"] == ["2026-11-15"]
    n = real.fact.groupby("period_type").size()
    assert n["PTD"] == n["QTD"] and n["PTD"] > 1000  # one fact per leaf and period
    assert real.dq["summary"]["fail"] == 0, [c for c in real.dq["checks"] if c["status"] == "fail"]
    ids = {c["id"]: c["status"] for c in real.dq["checks"]}
    assert ids["leaf-sum-equals-root:PTD"] == ids["leaf-sum-equals-root:QTD"] == "ok"


@pytest.mark.parametrize("period,chg,mon", [("PTD", 0.857118, -194.913), ("QTD", 0.844888, -3022.350)])
def test_total_matches_html_headline(real, period, chg, mon):
    t = aggregate(real.fact, period).iloc[0]
    assert t["fte"] == pytest.approx(9826.966, abs=1e-3)  # HTML: 9,827 FTE
    assert round(t["chg"] * 100, 1) == round(chg * 100, 1)  # HTML: 85.7 % / 84.5 %
    assert t["mon_var_kusd"] == pytest.approx(mon, abs=1e-3)  # HTML: -194.9K / -3,022.3K


def test_total_goal_and_variance_match_html(real):
    t = with_effective_goal(aggregate(real.fact, "PTD"), real.goals, "PTD").iloc[0]
    assert t["goal_source"] == "official"
    assert round(t["goal"] * 100, 1) == 86.1
    assert t["var_goal_pp_display"] == pytest.approx(-0.4)  # HTML: -0.4pp vs Target


# HTML "PTD by Management Level": FTE, monetized $K
HTML_LEVELS = {
    "Accenture Leadership": (191, -32.0),
    "Senior Manager": (936, 43.5),
    "Manager": (1119, -81.4),
    "Consultant": (3451, -95.3),
    "Analyst": (3599, -44.6),
    "Associate": (532, 14.9),
}


@pytest.mark.parametrize("level,expected", HTML_LEVELS.items())
def test_levels_match_html(real, level, expected):
    r = aggregate(real.fact, "PTD", ["level"]).set_index("level").loc[level]
    assert round(r["fte"]) == expected[0]
    # HTML shows 1 decimal; Leadership is -31.95 in the Detalle and -32.0 in the HTML (0.05 apart), hence the tolerance
    assert r["mon_var_kusd"] == pytest.approx(expected[1], abs=TOL_KUSD)


# HTML "PTD by Service": chargeability %, var vs official target (pp), monetized $K
HTML_SERVICES = {
    "Digital Core": (88.8, 0.1, 59.9),
    "Industry and Enterprise": (85.3, -0.9, -122.6),
    "Supply Chain and Engineering": (81.5, -3.2, -33.0),
    "Song": (82.4, -1.0, -62.9),
    "Cybersecurity": (90.1, 4.0, 33.6),
    "Finance": (81.9, -4.4, -21.7),
    "Talent": (86.3, 1.9, 11.7),
    "Client Groups": (39.8, -12.6, -83.9),
}


@pytest.mark.parametrize("svc,expected", HTML_SERVICES.items())
def test_services_match_html_with_official_goal(real, svc, expected):
    a = with_effective_goal(aggregate(real.fact, "PTD", ["l3"]), real.goals, "PTD", ["l3"]).set_index("l3").loc[svc]
    assert a["goal_source"] == "official"
    assert round(a["chg"] * 100, 1) == expected[0]
    assert a["var_goal_pp_display"] == pytest.approx(expected[1])  # the report subtracts already-rounded percentages
    assert abs(a["var_goal_pp"] - expected[1]) < 0.1  # the exact gap is within 0.1 pp of what the report prints
    assert a["mon_var_kusd"] == pytest.approx(expected[2], abs=TOL_KUSD)


# HTML "PTD by Country": FTE, chargeability %, monetized $K
HTML_COUNTRIES = {"Andorra": (26, 89.6, -1.1), "Portugal": (970, 87.7, -20.2), "Spain": (8831, 85.4, -173.6)}


def test_country_detail_is_complete_and_matches_html(real):
    """The full-detail Detalle fills country for 100 % of the FTE, so the country table of the report is reproducible."""
    ptd = real.fact[real.fact["period_type"] == "PTD"]
    assert ptd["country"].notna().all() or ptd.loc[ptd["country"].isna(), "fte"].sum() < 1e-6
    rows = aggregate(real.fact, "PTD", ["country"]).set_index("country")
    assert set(rows.index) == set(HTML_COUNTRIES)
    for country, (fte, chg, mon) in HTML_COUNTRIES.items():
        r = rows.loc[country]
        assert round(r["fte"]) == fte
        assert round(r["chg"] * 100, 1) == chg
        assert r["mon_var_kusd"] == pytest.approx(mon, abs=TOL_KUSD)


def test_dynamic_goal_estimate_is_close_to_what_the_source_reports(real):
    """Spec §2.3: the hours-weighted dynamic goal is an ESTIMATE (the source's weighting is unknown): it must stay within
    0.2 pp of the goals the source prints on the root and on every service total, and 0.1 pp on average."""
    g = real.goals[(real.goals["period_type"] == "PTD") & real.goals["dynamic_goal"].notna()]
    assert len(g) == 11  # 10 services with FTE + the root
    est_total = aggregate(real.fact, "PTD").iloc[0]["dynamic_goal"]
    est_l3 = aggregate(real.fact, "PTD", ["l3"]).set_index("l3")["dynamic_goal"]
    errs = []
    for _, r in g.iterrows():
        est = est_total if r["scope"] == "total" else est_l3[r["l3"]]
        errs.append(abs(est - r["dynamic_goal"]))
    assert max(errs) < 0.002 and sum(errs) / len(errs) < 0.001, errs


def test_keepler_is_the_documented_node(real):
    e = node_effect(real.fact, "PTD", "Digital Core > AI and Data > Keepler")
    assert round(e["fte"], 1) == 215.8  # HTML: 216 FTE
    assert round(e["mon_var_kusd"], 1) == -100.4
    dc = node_effect(real.fact, "PTD", "Digital Core > AI and Data > Keepler", scope_prefix="Digital Core")
    assert round(dc["effect_pp"], 2) == -0.80  # HTML says -0.9: method differs, see spec §2.7
