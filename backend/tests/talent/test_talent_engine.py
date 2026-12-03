"""Talent Acquisition engine on synthetic data: the positions, the pipeline, the filters, the hidden units and the months."""

from __future__ import annotations

import pytest

from tests.talent.conftest import CANDS, DEMAND, cands, frame, reqs


def test_positions_are_the_sums_by_requisition_status(eng):
    k = eng.recruiting_view(None)["kpi"]
    # open: 5x2 + 4x1 + 2x3 + 0 + hidden 5 = 25; frozen 3x2 = 6; canceled 8x1 = 8; filled = joiners 12 + committed 5 = 17
    assert (k["open"], k["frozen"], k["canceled"], k["filled"]) == (25, 6, 8, 17)
    assert (k["joiners"], k["committed"]) == (12, 5)
    assert k["open_reqs"] == 5 + 4 + 2 + 3 + 1


def test_percentages(eng):
    k = eng.recruiting_view(None)["kpi"]
    assert k["filled_pct"] == pytest.approx(17 / (25 + 17))
    assert k["canceled_pct"] == pytest.approx(8 / (25 + 6 + 8 + 17))


def test_overdue_is_positions_past_their_start_date(eng):
    k = eng.recruiting_view(None)["kpi"]
    assert k["open_overdue"] == 10 and k["open_overdue_pct"] == pytest.approx(10 / 25)
    assert k["frozen_overdue"] == 6  # frozen, start date 30 Sep


def test_filled_by_month_uses_start_dates_and_the_fiscal_year(eng):
    pts = {p["key"]: p for p in eng.recruiting_view(None)["filled_by_month"]}
    assert pts["PRE"]["label"] == "≤ Aug-26" and pts["PRE"]["joiners"] == 2
    assert (pts["2026-09"]["joiners"], pts["2026-10"]["joiners"]) == (6, 4)
    # the committed accepts whose start date (20 Oct) has passed land in November, with the one of 2027-01 after it
    assert pts["2026-11"]["committed"] == 3 and pts["2027-01"]["committed"] == 2 and "2026-12" in pts
    assert sum(p["pct"] for p in pts.values()) == pytest.approx(1)


def test_ageing_counts_open_requisitions_by_days_since_status_date(eng):
    a = {r["label"]: r["n"] for r in eng.recruiting_view(None)["ageing"]}
    # status date 1 Oct = 30 days old (not < 30); 20 Oct and 10 Oct are younger
    assert a["< 30 d"] == 2 + 3 + 1 and a["30 – 60 d"] == 5 and a["90 – 180 d"] == 4 and sum(a.values()) == 15


def test_overdue_ageing_is_in_positions(eng):
    o = {r["label"]: r["n"] for r in eng.recruiting_view(None)["overdue_ageing"]}
    assert o["15 – 30 d"] == 10 and sum(o.values()) == 10


def test_the_dimension_tables_add_up_and_hide_hidden_units(eng):
    dims = {d["title"]: d for d in eng.recruiting_view(None)["dims"]}
    unit = dims["Org Unit L3"]
    assert [r["label"] for r in unit["rows"]] == ["Alpha", "Beta"] and unit["hidden_inside"]
    assert unit["total"]["open"] == 25 and sum(r["open"] for r in unit["rows"]) == 20  # Commercial's 5 are in the total
    assert unit["total"]["total"] == 25 + 6 + 8 + 17
    assert [r["label"] for r in dims["Management level"]["rows"]] == ["7-Manager", "11-Analyst"]  # by number, not by name
    assert dims["Skill"]["rows"][0]["label"] == "SAP"


def test_pipeline(eng):
    p = eng.recruiting_view(None)["pipeline"]["kpi"]
    from tests.talent.conftest import CANDS

    assert p["total"] == sum(row[-1] for row in CANDS)
    assert (p["joiners"], p["committed"], p["offer_rejected"]) == (12, 5, 4)
    assert p["offers"] == 12 + 5 + 4 and p["offer_rejected_pct"] == pytest.approx(4 / 21)
    assert p["in_process"] == 10 + 6 + 5 and p["rejected"] == 20 and p["declined"] == 2


def test_economic_reasons_are_grouped_and_sources_are_the_joiners(eng):
    pl = eng.recruiting_view(None)["pipeline"]
    assert pl["reasons"][0] == {"label": "Economic reasons", "n": 3, "pct": 0.75}
    assert {s["label"]: s["n"] for s in pl["sources"]} == {"Job Boards": 8, "From A Person": 4}


def test_candidate_tables(eng):
    t = {x["title"]: x for x in eng.recruiting_view(None)["cand_tables"]}
    assert [r["label"] for r in t["Org Unit L3"]["rows"]] == ["Alpha", "Beta"]
    assert t["Org Unit L3"]["total"]["joiners"] == 12 and t["Org Unit L3"]["hidden_inside"]
    assert sum(r["total"] for r in t["Org Unit L3"]["rows"]) == t["Org Unit L3"]["total"]["total"] - 5  # Commercial's 5 candidates


def test_filters(eng):
    v = eng.recruiting_view(None, country="Portugal")
    assert v["kpi"]["open"] == 6 and v["label"] == "SPP Iberia · Portugal"
    assert eng.recruiting_view(None, l3="Alpha", level="11-Analyst")["kpi"]["open"] == 10
    assert eng.recruiting_view(None, skill="AI")["label"] == "SPP Iberia · AI"
    assert "Commercial" not in eng.options()["units"] and eng.options()["levels"] == ["7-Manager", "11-Analyst"]


def test_a_month_without_a_file(eng):
    assert eng.recruiting_view("2026-12")["month"] == "2026-10"
    with pytest.raises(LookupError):
        eng.recruiting_view("2026-08")


def test_a_second_monthly_file_extends_the_trend(two_months):
    t = two_months.recruiting_view(None)["trend"]
    assert [p["month"] for p in t] == ["2026-09", "2026-10"]
    assert t[0]["open"] == 7 and t[0]["joiners"] == 3 and t[1]["open"] == 25
    assert two_months.recruiting_view("2026-09")["kpi"]["open"] == 7


def test_org_unit_l1_and_l2_filters(eng):
    assert eng.recruiting_view(None, l1="Reinvention Services")["kpi"]["open"] == 6  # Beta only
    v = eng.recruiting_view(None, l2="SPP")
    assert v["kpi"]["open"] == 25 - 6  # Alpha (14) and the hidden unit (5), not Beta
    assert v["label"] == "SPP" and v["filters"]["l2"] == "SPP"
    assert eng.recruiting_view(None, l1="Reinvention Services", l2="SPP")["kpi"]["open"] == 0  # no such pair


def test_options_cascade(eng):
    o = eng.options(None)
    assert o["l1"] == ["EMEA Market", "Reinvention Services"] and set(o["l2"]) == {"SPP", "Technology"}
    o = eng.options(None, "Reinvention Services")
    assert o["l2"] == ["Technology"] and o["units"] == ["Beta"]
    assert eng.options(None, None, "SPP")["units"] == ["Alpha"]  # the hidden unit is not offered


def test_monthly_closed_and_due(eng):
    m = {p["key"]: p for p in eng.recruiting_view(None)["monthly"]}
    # closed = filled by start month (Sep 6, Oct 4, the committed accepts of Nov 3 and Jan 2)
    assert m["2026-09"]["closed"] == 6 and m["2026-10"]["closed"] == 4 and m["2026-11"]["closed"] == 3
    # due = open positions by the month of their target start date: Oct 10 (Alpha analysts), Nov 6 (Beta), Dec 4 + 5 (Alpha managers, hidden unit)
    assert (m["2026-10"]["due"], m["2026-11"]["due"], m["2026-12"]["due"]) == (10, 6, 4 + 5)
    # the requisitions with no target date are the 3 of Beta with no positions: nothing to place
    assert sum(p["due"] for p in m.values()) == eng.recruiting_view(None)["kpi"]["open"]


def test_a_position_due_before_the_fiscal_year_counts_in_its_first_month(eng):
    late = reqs([("Open", 2, "Alpha", "SAP", "11-Analyst", "Spain", "Madrid", "2026-07-15", "2026-05-01", 3)])
    e = type(eng)({"2026-10": frame(reqs(DEMAND) + late + cands(CANDS))}, {"2026-10": eng.dates["2026-10"]})
    assert e.recruiting_view(None)["monthly"][0]["due"] == 6  # 3 x 2 positions due in July, counted in September
