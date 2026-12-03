"""Attrition on a synthetic flat export: the stored totals and the finest rows, the rates, the cascading filters, the hidden units."""

from __future__ import annotations

from datetime import date

import pytest

from app.attrition import source
from app.attrition.engine import Attrition
from tests.attrition.conftest import FILTERS, MEASURES, sheet


def test_the_period_comes_from_the_filter_text_or_else_from_the_name():
    assert source.date_of_filters(FILTERS) == date(
        2026, 10, 31
    )  # «before 01/11/2026» = the last day of October
    assert source.date_of_filters("Date el o después del 01/10/2026") == date(2026, 10, 1)
    assert source.date_of_filters("no dates") is None
    assert source.date_of_name("HC & Attrition 31st Oct FY27.xlsx") == date(2026, 10, 31)
    assert source.date_of_name("HC & Attrition 30th Jun FY26.xlsx") == date(2026, 6, 30)
    with pytest.raises(source.SourceError):
        source.date_of_name("HC & Attrition.xlsx")


def test_nodes_and_leaves_are_told_apart(cube):
    assert set(cube.nodes["depth"]) == {0, 1, 2, 3, 4} and len(cube.leaves) == 8
    assert (cube.leaves["level"] != "").all() and cube.leaves["level"].notna().all()
    country = cube.nodes[cube.nodes["depth"] == 0]
    assert (
        sorted(country["country"]) == ["Portugal", "Spain"] and country["org2"].isna().all()
    )  # the grand total row is not a node


def test_an_old_layout_is_refused():
    with pytest.raises(source.SourceError, match="not the flat HC & Attrition export"):
        source.parse([["Org 2", "MLG", "Beginning FY HC"], ["SPP", "Analyst", 1]], "old.xlsx")


def test_a_truncated_export_is_explained_not_misread():
    rows = sheet()
    rows.append(
        ["Exported data exceeded the allowed volume. Some data may have been omitted."]
        + [""] * (5 + len(MEASURES))
    )
    with pytest.raises(
        source.SourceError, match="incomplete.*Portugal, Spain.*Export only the rows that have data"
    ):
        source.parse(rows, "HC & Attrition.xlsx")


def test_the_rates_are_the_separations_over_the_average_headcount_annualised(eng):
    k = eng.attrition_view()["kpi"]
    assert (k["hc_begin"], k["hc_end"]) == (820, 806)
    assert k["voluntary_12m"]["n"] == 95 and k["involuntary_12m"]["n"] == 13
    assert k["total_12m"]["rate"] == pytest.approx(108 / 820)
    assert k["total_1m"]["n"] == 9 and k["total_1m"]["rate"] == pytest.approx(
        9 / 820 * 12
    )  # 1 month: annualised
    assert k["year_growth"] == -14 and k["year_growth_pct"] == pytest.approx(-14 / 820)


def test_with_no_filter_it_is_every_org_unit_2_and_the_table_lists_org_unit_2(eng):
    v = eng.attrition_view()
    assert v["label"] == "All Org Units" and v["tables"]["children"]["title"] == "Org Unit 2"
    assert [r["label"] for r in v["tables"]["children"]["rows"]] == ["SPP", "Technology"]
    assert [r["label"] for r in v["tables"]["country"]["rows"]] == ["Spain", "Portugal"]


def test_each_org_unit_level_opens_the_next_one_down(eng):
    v = eng.attrition_view(org2="SPP")
    assert (
        v["label"] == "SPP"
        and v["kpi"]["hc_end"] == 506
        and v["kpi"]["total_12m"]["rate"] == pytest.approx(74 / 510)
    )
    assert v["tables"]["children"]["title"] == "Org Unit 3" and [
        r["label"] for r in v["tables"]["children"]["rows"]
    ] == ["Alpha", "Beta"]  # largest first
    v = eng.attrition_view(org2="SPP", org3="Alpha")
    assert v["label"] == "SPP › Alpha" and v["kpi"]["total_12m"]["rate"] == pytest.approx(26 / 210)
    assert v["tables"]["children"]["title"] == "Org Unit 4" and [
        r["label"] for r in v["tables"]["children"]["rows"]
    ] == ["Guild"]
    v = eng.attrition_view(org2="SPP", org3="Alpha", org4="Guild")
    assert v["tables"]["children"]["title"] == "Org Unit 5" and [
        r["label"] for r in v["tables"]["children"]["rows"]
    ] == ["G1"]
    v = eng.attrition_view(org2="SPP", org3="Alpha", org4="Guild", org5="G1")
    assert (
        v["tables"]["children"]["title"] is None and v["tables"]["children"]["rows"] == []
    )  # nothing below Org Unit 5


def test_each_org_unit_level_needs_the_one_above(eng):
    with pytest.raises(LookupError, match="needs the one above"):
        eng.attrition_view(org3="Alpha")
    with pytest.raises(LookupError, match="needs the one above"):
        eng.attrition_view(org2="SPP", org4="Guild")


def test_the_country_crosses_with_every_level(eng):
    v = eng.attrition_view(country="Portugal", org2="SPP", org3="Alpha")
    assert (
        v["label"] == "SPP › Alpha · Portugal"
        and v["kpi"]["hc_end"] == 38
        and v["tables"]["country"]["rows"] == []
    )  # one country: no country table
    assert (
        eng.attrition_view(country="Spain")["kpi"]["hc_end"] == 758
        and eng.attrition_view(country="Portugal")["kpi"]["hc_end"] == 48
    )
    with pytest.raises(LookupError, match="has nobody in Portugal"):
        eng.attrition_view(country="Portugal", org2="SPP", org3="Beta")
    with pytest.raises(LookupError, match="not a country"):
        eng.attrition_view(country="Narnia")


def test_the_options_follow_what_is_chosen(eng):
    o = eng.options()
    assert o["countries"] == ["Portugal", "Spain"] and o["org2"] == ["SPP", "Technology"] and o["org3"] == []
    assert eng.options(org2="SPP")["org3"] == ["Alpha", "Beta"]  # Commercial is hidden
    assert eng.options(org2="SPP", org3="Alpha")["org4"] == ["Guild"]
    assert eng.options(country="Portugal", org2="SPP")["org3"] == ["Alpha"]
    assert eng.options(org2="Technology")["org3"] == ["Alpha"]  # the same name under another Org Unit 2


def test_hidden_units_are_not_listed_but_are_in_the_total(eng):
    v = eng.attrition_view(org2="SPP")
    assert (
        "Commercial" not in [r["label"] for r in v["tables"]["children"]["rows"]]
        and v["tables"]["children"]["hidden_inside"]
    )
    assert (
        sum(r["hc_end"] for r in v["tables"]["children"]["rows"]) < v["kpi"]["hc_end"]
    )  # 95 people of Commercial are inside 506
    assert "Commercial" not in eng.options(org2="SPP")["org3"] and "Commercial" not in eng.units()
    with pytest.raises(LookupError, match="No data is shown"):
        eng.attrition_view(org2="SPP", org3="Commercial")


def test_a_name_under_two_parents_is_two_units(eng):
    assert sorted(eng.units()["Alpha"]) == [("SPP", "Alpha"), ("Technology", "Alpha")]
    assert eng.attrition_view(org2="Technology", org3="Alpha")["kpi"]["hc_end"] == 300
    with pytest.raises(LookupError, match="not in the file"):
        eng.attrition_view(org2="SPP", org3="Tech4")


def test_a_level_group_gives_exact_counts_and_marked_estimates(eng):
    v = eng.attrition_view(org2="SPP", level="Analyst")
    assert v["label"] == "SPP · Analyst" and (v["kpi"]["hc_begin"], v["kpi"]["hc_end"]) == (460, 456)
    assert (
        v["kpi"]["total_12m"]["n"] == 72
        and v["kpi"]["estimated"]
        and v["kpi"]["total_12m"]["rate"] == pytest.approx(72 / 460)
    )
    assert not eng.attrition_view(org2="SPP")["kpi"]["estimated"]
    assert [r["label"] for r in v["tables"]["children"]["rows"]] == ["Beta", "Alpha"] and v["tables"][
        "children"
    ]["rows"][0]["estimated"]
    assert [r["label"] for r in eng.attrition_view(org2="SPP")["levels"]] == ["Manager", "Analyst", "Total"]
    with pytest.raises(LookupError, match="has no Associate people"):
        eng.attrition_view(org2="SPP", level="Associate")
    with pytest.raises(LookupError, match="not a level group"):
        eng.attrition_view(level="Janitor")


def test_the_average_headcount_of_a_level_is_the_units_shared_out():
    from tests.attrition.conftest import LEAVES

    e = Attrition(source.parse(sheet(avg_factor=0.5), "synthetic")[0], date(2026, 10, 31))
    node = e.attrition_view(org2="SPP", org3="Beta")["kpi"]
    assert node["avg_hc_12m"] == 100 and node["total_12m"]["rate"] == pytest.approx(
        44 / 100
    )  # the unit's own average headcount is used as it is
    lv = e.attrition_view(org2="SPP", org3="Beta", level="Analyst")["kpi"]
    assert lv["avg_hc_12m"] == pytest.approx(100) and lv["total_12m"]["n"] == 44  # one level: all of it
    alpha = e.attrition_view(org2="SPP", org3="Alpha", level="Manager")[
        "kpi"
    ]  # 50 of the 210 leaf average, of a node average of 105
    assert alpha["avg_hc_12m"] == pytest.approx(105 * 50 / 210) and len(LEAVES) == 8


def test_no_period_filter_and_no_trend_in_the_view(eng):
    v = eng.attrition_view()
    assert v["month"] == "2026-10" and "trend" not in v and "months" not in v


def test_the_engine_carries_the_problems(cube):
    e = Attrition(cube, date(2026, 10, 31), problems=[("x.xlsx", "why")])
    assert e.meta_view()["problems"] == [{"name": "x.xlsx", "why": "why"}]


def test_a_file_that_cannot_be_read_is_reported_and_does_not_hide_a_good_one(tmp_path):
    import pandas as pd

    pd.DataFrame(sheet()).to_excel(tmp_path / "HC & Attrition.xlsx", header=False, index=False)
    (tmp_path / "HC & Attrition 31st Oct FY27.xlsx").write_bytes(b"not a workbook")
    cube, file, problems = source.load(tmp_path)
    assert file.month == "2026-10" and len(cube.leaves) == 8
    assert [p[0] for p in problems] == ["HC & Attrition 31st Oct FY27.xlsx"] and "Cannot read" in problems[0][
        1
    ]
