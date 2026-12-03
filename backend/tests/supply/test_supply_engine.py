"""Supply & Demand engine on synthetic data: the definitions, the filters, the hidden units, the months and the imported history."""

from __future__ import annotations

import pytest

from app.supply.engine import _overdue_state


def test_supply_kpis_use_the_spp_scope(eng):
    k = eng.supply_view("2026-10")["kpi"]
    # SPP = 60+10+5+2+13+40+8+10 (Commercial is hidden from lists, not from totals); ATC (Technology) is outside SPP
    assert k["hc"] == 148
    assert (k["now"], k["coming"], k["total"], k["lta"]) == (23, 2, 25, 13)
    assert k["pct"] == pytest.approx(25 / 148)


def test_hidden_units_are_not_listed_but_count_in_the_total(eng):
    v = eng.supply_view("2026-10")
    assert [r["label"] for r in v["by_unit"]] == ["Alpha", "Beta"]  # Commercial is hidden
    assert v["kpi"]["hc"] == 148 > sum(r["hc"] for r in v["by_unit"])
    assert "Commercial" not in eng.options("2026-10")["units"]


def test_units_open_into_levels_most_senior_first(eng):
    alpha = next(r for r in eng.supply_view("2026-10")["by_unit"] if r["label"] == "Alpha")
    assert [c["label"] for c in alpha["children"]] == ["Manager", "Analyst"]
    assert sum(c["hc"] for c in alpha["children"]) == alpha["hc"] == 90


def test_choosing_a_unit_lists_its_l4_and_atc_has_no_spp_restriction(eng):
    v = eng.supply_view("2026-10", l3="Alpha")
    assert v["unit_title"] == "Org Unit L4" and {r["label"] for r in v["by_unit"]} == {"A1", "A2"}
    atc = eng.supply_view("2026-10", l3="ATC Global Network")
    assert atc["kpi"]["hc"] == 50 and atc["kpi"]["total"] == 20


def test_country_and_level_filters_narrow_everything(eng):
    v = eng.supply_view("2026-10", country="Portugal", level="Consultant")
    assert v["kpi"]["hc"] == 48 and v["kpi"]["lta"] == 8
    # the level table ignores the level filter (it is where it is chosen)
    assert {r["label"] for r in eng.supply_view("2026-10", level="Manager")["by_level"]} >= {"Manager", "Analyst", "Consultant"}


def test_supply_trend_has_a_point_per_file(eng):
    t = eng.supply_view("2026-10")["trend"]
    assert [p["month"] for p in t] == ["2026-09", "2026-10"]
    assert t[0]["hc"] == 120 and t[0]["total"] == 0 and t[1]["total"] == 25


def test_demand_definitions(eng):
    k = eng.demand_view("2026-10")["kpi"]
    # open: Alpha 10+4+6, Beta 5+2, Commercial 9 -> 36; on hold (3) is apart; filled and cancelled are not open demand
    assert k["open"] == 36 and k["on_hold"] == 3 and k["roles"] == 36 + 3 + 7 + 4
    assert k["sold"] == 10 + 6 + 2 + 9 and k["not_sold"] == 4 + 5
    assert k["overdue"] == 4 + 2 and k["overdue_pct"] == pytest.approx(6 / 36)
    assert k["overdue_state"] == "alert"  # 16,7 % is above the 15 % alert


def test_overdue_thresholds():
    assert [_overdue_state(x) for x in (0.0, 0.08, 0.081, 0.149, 0.15, 0.4, None)] == ["ok", "ok", "watch", "watch", "alert", "alert", "ok"]


def test_role_statuses_reconcile_with_the_file(eng):
    v = eng.demand_view("2026-10")
    assert sum(s["roles"] for s in v["statuses"]) == v["kpi"]["roles"]
    assert [s["label"] for s in v["statuses"]][:5] == ["Open - New", "Open - In Process", "Open - Need Project Feedback", "Open - Confirming Candidate", "On-Hold"]


def test_demand_by_unit_hides_hidden_units_and_opens_into_levels(eng):
    v = eng.demand_view("2026-10")
    assert [r["label"] for r in v["by_unit"]] == ["Alpha", "Beta"]
    alpha = v["by_unit"][0]
    assert alpha["open"] == 20 and [c["label"] for c in alpha["children"]] == ["Manager", "Analyst"]
    assert v["clients"][0]["label"] == "BBVA" and v["clients"][0]["open"] == 23


def test_demand_filters(eng):
    v = eng.demand_view("2026-10", country="Portugal")
    assert v["kpi"]["open"] == 7 and v["by_unit"][0]["label"] == "Beta"
    assert eng.demand_view("2026-10", l3="Alpha", level="Manager")["kpi"]["open"] == 6


def test_history_fills_the_months_before_the_first_file(eng):
    t = eng.demand_view("2026-10")["trend"]
    # the history knows Jul, Aug and Sep; the Sep file takes over Sep, so only Jul and Aug come from history
    assert [(p["month"], p["source"]) for p in t] == [("2026-07", "history"), ("2026-08", "history"), ("2026-09", "files"), ("2026-10", "files")]
    assert (t[2]["sold"], t[2]["not_sold"]) == (8, 5)
    assert eng.demand_view("2026-10")["trend_note"] == "approximate"


def test_history_is_used_only_for_scopes_it_has(eng):
    assert [p["source"] for p in eng.demand_view("2026-10", country="Spain")["trend"]] == ["history", "files", "files"]
    assert {p["source"] for p in eng.demand_view("2026-10", l3="Beta")["trend"]} == {"files"}  # no history for that unit
    assert {p["source"] for p in eng.demand_view("2026-10", level="Manager")["trend"]} == {"files"}  # none under a level filter


def test_a_month_without_a_file_uses_the_latest_before_it(eng):
    v = eng.supply_view("2026-12")
    assert v["month"] == "2026-10" and v["requested"] == "2026-12"
    with pytest.raises(LookupError):
        eng.supply_view("2026-08")


def test_a_new_monthly_file_extends_the_trend(eng):
    from tests.supply.conftest import SUPPLY_OCT, people

    eng.supply["2026-11"] = people("2026-11-30", SUPPLY_OCT)
    assert [p["month"] for p in eng.supply_view(None)["trend"]] == ["2026-09", "2026-10", "2026-11"]
    assert eng.meta_view()["latest"] == "2026-11"
