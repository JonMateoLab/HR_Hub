"""KPI rules on the synthetic pivot: hours-based aggregation and the official -> dynamic -> none goal rule."""

from __future__ import annotations

import pytest

from app.cargable.ingest import build_load
from app.cargable.kpis import aggregate, node_effect, with_effective_goal
from tests.cargable.synthetic_detalle import make_raw


@pytest.fixture()
def load():
    return build_load(make_raw(), "0" * 64, "synthetic.xlsx")


def test_chargeability_is_hours_ratio_not_mean_of_percentages(load):
    total = aggregate(load.fact, "PTD").iloc[0]
    assert total["chg"] == pytest.approx(1550 / 1900)
    by_level = aggregate(load.fact, "PTD", ["level"]).set_index("level")
    assert by_level.loc["Analyst", "chg"] == pytest.approx((900 + 190) / (1000 + 200))  # not (0.9 + 0.95) / 2


def test_root_uses_official_target_with_source(load):
    t = with_effective_goal(aggregate(load.fact, "PTD"), load.goals, "PTD").iloc[0]
    assert t["goal_source"] == "official" and t["goal"] == pytest.approx(0.86)
    assert t["var_goal_pp"] == pytest.approx((1550 / 1900 - 0.86) * 100)


def test_service_uses_its_own_official_target(load):
    a = with_effective_goal(aggregate(load.fact, "PTD", ["l3"]), load.goals, "PTD", ["l3"]).iloc[0]
    assert a["goal_source"] == "official" and a["goal"] == pytest.approx(0.85)


def test_without_official_target_falls_back_to_dynamic_weighted_by_hours(load):
    by = with_effective_goal(aggregate(load.fact, "PTD", ["level"]), load.goals, "PTD", ["level"]).set_index("level")
    assert (by["goal_source"] == "dynamic").all()
    # Manager has one leaf with 0.70; Analyst's second leaf has no goal and is left out of both sides -> 0.88
    assert by.loc["Manager", "goal"] == pytest.approx(0.70)
    assert by.loc["Analyst", "goal"] == pytest.approx(0.88)


def test_no_goal_at_all_is_shown_as_none_not_invented(load):
    y = with_effective_goal(aggregate(load.fact, "PTD", ["node_path"]), load.goals, "PTD", ["node_path"]).set_index("node_path")
    assert y.loc["A > Y", "goal_source"] == "none"
    assert y.loc["A > Y", "goal"] != y.loc["A > Y", "goal"]  # NaN
    assert y.loc["A > Y", "var_goal_pp"] != y.loc["A > Y", "var_goal_pp"]


def test_previous_period_uses_the_source_value_where_it_exists_and_flags_the_estimate(load):
    import pandas as pd

    goals = load.goals.copy()
    goals.loc[(goals["period_type"] == "PTD") & (goals["scope"] == "total"), "prev_chg"] = 0.5  # source says 50 %
    goals.loc[(goals["period_type"] == "PTD") & (goals["scope"] == "l3"), "prev_chg"] = 0.6
    total = with_effective_goal(aggregate(load.fact, "PTD"), goals, "PTD").iloc[0]
    assert total["prev_chg"] == pytest.approx(0.5) and bool(total["prev_is_estimate"]) is False
    assert total["var_prev_pp"] == pytest.approx((1550 / 1900 - 0.5) * 100)
    svc = with_effective_goal(aggregate(load.fact, "PTD", ["l3"]), goals, "PTD", ["l3"]).iloc[0]
    assert svc["prev_chg"] == pytest.approx(0.6) and bool(svc["prev_is_estimate"]) is False
    lvl = with_effective_goal(aggregate(load.fact, "PTD", ["level"]), goals, "PTD", ["level"])
    assert lvl["prev_is_estimate"].all()  # no source value for a management level: hours-weighted estimate
    a = lvl.set_index("level").loc["Analyst"]
    assert a["prev_chg"] == pytest.approx((0.85 * 1000 + 0.90 * 200) / 1200)
    assert isinstance(lvl["prev_chg"], pd.Series)


def test_display_variance_subtracts_rounded_percentages_like_the_report():
    from app.cargable.kpis import display_var_pp

    # Song in the 15/11 report: 82.36 % vs 83.44 % prints -1.0 pp (82.4 - 83.4) although the exact gap is -1.08 pp
    assert display_var_pp(0.823591, 0.834379) == pytest.approx(-1.0)
    assert display_var_pp(0.81868, 0.863474) == pytest.approx(-4.4)  # Finance: exact -4.48
    assert display_var_pp(0.5, 0.5) == pytest.approx(0.0)


def test_monetized_is_only_summed(load):
    assert aggregate(load.fact, "QTD").iloc[0]["mon_var_kusd"] == pytest.approx(-3.6 * 3)
    lv = aggregate(load.fact, "PTD", ["level"]).set_index("level")
    assert lv["mon_var_kusd"].sum() == pytest.approx(-3.6)


def test_fte_share_and_category_pct(load):
    lv = aggregate(load.fact, "PTD", ["level"])
    assert lv["fte_share"].sum() == pytest.approx(1.0)
    assert "pct_S&U" in lv.columns and "pct_PD&R" in lv.columns


def test_node_effect_removes_node_from_numerator_and_denominator(load):
    e = node_effect(load.fact, "PTD", "A > Y")
    assert e["chg_with"] == pytest.approx(1550 / 1900)
    assert e["chg_without"] == pytest.approx((1550 - 190) / (1900 - 200))
    assert e["effect_pp"] == pytest.approx((1550 / 1900 - 1360 / 1700) * 100)
    assert e["fte"] == pytest.approx(2.0)
