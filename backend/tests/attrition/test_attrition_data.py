"""Attrition on the REAL export. Skipped with an explicit reason when «HC & Attrition.xlsx» is not in the usual folder.

The figures are those the file prints and the engine's definitions give; they are pinned so a change of definition is noticed.
"""

from __future__ import annotations

import pytest

from app.attrition import ask

pytestmark = pytest.mark.data


def test_the_period_comes_from_the_filter_text(real_eng):
    assert real_eng.month == "2026-10" and real_eng.countries == ["Andorra", "Portugal", "Spain"]


def test_the_whole_file_and_spp_in_october(real_eng):
    k = real_eng.attrition_view()["kpi"]
    assert (k["hc_begin"], k["hc_end"], k["total_12m"]["n"]) == (23715, 22671, 4285)
    s = real_eng.attrition_view(org2="SPP")["kpi"]
    assert (s["hc_end"], s["total_12m"]["n"]) == (9886, 1545)
    assert [r["label"] for r in real_eng.attrition_view()["tables"]["children"]["rows"]] == [
        "SPP",
        "Technology",
        "Industry and Process",
    ]


def test_every_rate_of_the_file_is_reproduced_from_its_separations(real_eng):
    from app.methodology import attrition_checks

    check = next(c for c in attrition_checks(real_eng) if c["id"] == "rates-reproduce")
    assert check["status"] == "ok", check


def test_the_finest_rows_add_up_to_the_totals(real_eng):
    from app.methodology import attrition_checks

    check = next(c for c in attrition_checks(real_eng) if c["id"] == "levels-add-up")
    assert check["status"] == "ok", check


def test_the_listed_units_are_part_of_spp_and_the_rest_is_inside_the_total(real_eng):
    v = real_eng.attrition_view(org2="SPP")
    rows = v["tables"]["children"]
    assert sum(r["hc_end"] for r in rows["rows"]) < v["kpi"]["hc_end"] and rows["hidden_inside"]
    assert rows["title"] == "Org Unit 3"


def test_the_cascade_goes_down_to_org_5_and_no_hidden_unit_is_offered(real_eng):
    from app.cargable import views

    o = real_eng.options(org2="SPP", org3="Digital Core")
    assert "Digital Core" in real_eng.options(org2="SPP")["org3"] and o["org4"]
    names = {
        n
        for k in ("org2", "org3", "org4", "org5")
        for n in real_eng.options(org2="SPP", org3="Digital Core", org4=o["org4"][0])[k]
    }
    assert not views.hidden_units() & names
    v = real_eng.attrition_view(country="Spain", org2="SPP", org3="Digital Core", org4=o["org4"][0])
    assert v["tables"]["children"]["title"] == "Org Unit 5" and v["kpi"]["hc_end"] > 0


def test_a_real_question(real_eng):
    a = ask.answer("Which unit has the highest voluntary attrition?", real_eng)
    assert a["verified"] and "Supply Chain and Engineering" in a["answer_md"]
    assert "**15,1 %**" in ask.answer("How is attrition doing in SPP?", real_eng)["answer_md"]
