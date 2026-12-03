"""The HC Plan engine on a small synthetic export: definitions, quarters without months, totals, hidden units."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from app.cargable.api import create_app
from app.hcplan import source
from app.hcplan.engine import Plan, _rates
from app.hcplan.store import PlanStore


def _not_strict(token: str):
    pytest.fail(f"non-strict JSON constant {token}")


def seg(plan: Plan, key: str) -> dict:
    return next(r for r in plan.segments()["rows"] if r["key"] == key)


def test_year_figures_follow_the_definitions(syn_plan):
    mu = seg(syn_plan, "MU")["cur"]  # MU = EMEA Market / SPP: Alpha + Beta + Commercial, all countries
    # six monthly periods + Q3 + Q4 of the plan year
    assert mu["periods"] == 8 and mu["actual_periods"] == 2
    # joiners: (2+1)*6 months + 5 + 5 (Alpha), 1*6 + 2 + 2 (Beta), 1*6 + 1 + 1 (Commercial); organic and inorganic apart
    assert mu["org_j"] == (2 * 6 + 5 + 5) + (1 * 6 + 2 + 2) + (1 * 6 + 1 + 1)
    assert mu["inorg_j"] == 6
    assert mu["tot_j"] == mu["org_j"] + mu["inorg_j"]
    assert mu["vol_a"] == (2 * 6 + 5 + 5) + (1 * 6 + 2 + 2) + (1 * 6 + 1 + 1)
    assert mu["inv_a"] == (1 * 6 + 2 + 2) + (2 * 6 + 2 + 2)
    assert mu["tot_a"] == mu["vol_a"] + mu["inv_a"]
    assert mu["promos"] == (1 * 6 + 3 + 3) + (0 * 6 + 1 + 1)


def test_start_is_the_first_periods_beginning_and_end_the_last_periods_ending(syn_plan):
    cur, prior = seg(syn_plan, "MU")["cur"], seg(syn_plan, "MU")["prior"]
    assert prior["beg"] == 150.0  # 100 + 40 + 10
    assert cur["beg"] == prior["end"]  # the plan year starts where the year before ended
    assert cur["end"] == cur["beg"] + cur["tot_j"] - cur["tot_a"]


def test_rates_use_the_average_of_start_and_end(syn_plan):
    cur = seg(syn_plan, "MU")["cur"]
    avg = (cur["beg"] + cur["end"]) / 2
    assert cur["attr_rate"] == pytest.approx(cur["tot_a"] / avg * 100)
    assert cur["vol_rate"] + cur["inv_rate"] == pytest.approx(cur["attr_rate"])
    assert cur["pct_org"] == pytest.approx((cur["org_j"] - cur["tot_a"]) / cur["beg"] * 100)
    assert cur["pct_inorg"] == pytest.approx(cur["inorg_j"] / cur["beg"] * 100)
    assert cur["promo_rate"] == pytest.approx(cur["promos"] / cur["beg"] * 100)


def test_a_rate_without_base_is_none_not_zero():
    r = _rates({"beg": 0.0, "end": 0.0, "org_j": 3.0, "inorg_j": 0.0, "vol_a": 1.0, "inv_a": 0.0, "promos": 0.0})
    assert r["attr_rate"] is None and r["pct_org"] is None and r["promo_rate"] is None


def test_the_total_is_the_sum_of_the_five_segments(syn_plan):
    rows = syn_plan.segments()["rows"]
    parts, total = [r for r in rows if r["key"] != "Total" and not r["memo"]], next(r for r in rows if r["key"] == "Total")
    for k in ("beg", "end", "org_j", "inorg_j", "vol_a", "inv_a", "promos"):
        assert total["cur"][k] == pytest.approx(sum(p["cur"][k] for p in parts)), k
        assert total["prior"][k] == pytest.approx(sum(p["prior"][k] for p in parts)), k


def test_atc_and_go_are_defined_per_country(syn_plan):
    assert seg(syn_plan, "ATC_ES")["cur"]["end"] > 0
    assert seg(syn_plan, "ATC_PT")["cur"]["end"] == 0 and seg(syn_plan, "GO_ES")["cur"]["end"] == 0
    assert seg(syn_plan, "GO_PT")["cur"]["inv_a"] == (5 * 6 + 6 + 6)


def test_periods_say_what_is_actual_and_what_is_plan(syn_plan):
    meta = syn_plan.meta_view()
    assert meta["actuals_through"] == "Oct 2026"
    assert [p["label"] for p in meta["periods"]] == ["Sep 2026", "Oct 2026", "Nov 2026", "Dec 2026", "Jan 2027", "Feb 2027", "Q3", "Q4"]
    assert [p["actual"] for p in meta["periods"]] == [True, True, False, False, False, False, False, False]
    assert [p["kind"] for p in meta["periods"]][-2:] == ["quarter", "quarter"]


def test_involuntary_exits_by_country_add_up_to_the_five_segments(syn_plan):
    rows = syn_plan.involuntary_by_country()["rows"]
    total = rows[-1]
    assert total["total"] and total["cur"] == pytest.approx(sum(r["cur"] for r in rows[:-1]))
    assert sum(total["q"]) == pytest.approx(total["cur"])
    assert total["cur"] == pytest.approx(seg(syn_plan, "Total")["cur"]["inv_a"])
    assert [r["label"] for r in rows[:-1]] == ["Spain", "Portugal"]  # Andorra has nothing: not listed


def test_units_hide_what_the_portal_hides_but_the_totals_keep_it(syn_plan):
    d = syn_plan.dimension("unit")
    labels = [r["label"] for r in d["rows"]]
    assert "Commercial" not in labels and set(labels) == {"Alpha", "Beta"}
    assert d["total"]["cur"]["beg"] == seg(syn_plan, "MU")["cur"]["beg"]  # the MU total still includes Commercial
    assert sum(r["cur"]["beg"] for r in d["rows"]) < d["total"]["cur"]["beg"]
    assert syn_plan.hidden_in_data() == ["Commercial"]


def test_dimension_by_country_and_level(syn_plan):
    assert {r["label"] for r in syn_plan.dimension("country")["rows"]} == {"Spain", "Portugal"}
    assert [r["label"] for r in syn_plan.dimension("level")["rows"]] == ["Analyst"]


def test_evolution_has_one_point_per_period_and_the_year_before(syn_plan):
    ev = syn_plan.evolution("MU")
    assert len(ev["points"]) == 8 and len(ev["prior_points"]) == 12
    assert ev["points"][0]["beg"] == seg(syn_plan, "MU")["cur"]["beg"]
    assert all(p["net"] == pytest.approx(p["end"] - p["beg"]) for p in ev["points"])


def test_narrowing_is_only_for_the_mu(syn_plan):
    with pytest.raises(ValueError):
        syn_plan.scope_periods(2027, seg="ATC_ES", l3="Alpha")


# ---- the file ---------------------------------------------------------------------------------------------------
def test_file_name_gives_plan_year_and_date(tmp_path):
    p = tmp_path / "All Iberia MU - ATP Data Export_FY27_as of 11-20.xlsb"
    m = source.meta_of(p)
    assert (m.fy, m.prior_fy, m.as_of.isoformat()) == (2027, 2026, "2026-11-20")  # November is in calendar 2026: the FY starts in September
    assert source.meta_of(tmp_path / "x ATP Data Export_FY27_as of 02-05.xlsb").as_of.isoformat() == "2027-02-05"


def test_latest_export_is_chosen_by_the_date_in_its_name(tmp_path):
    for n in ("A ATP Data Export_FY27_as of 10-20.xlsb", "A ATP Data Export_FY27_as of 11-20.xlsb", "A ATP Data Export_FY27_as of 02-05.xlsb"):
        (tmp_path / n).write_bytes(b"")
    assert source.find_atp(tmp_path).name.endswith("as of 02-05.xlsb")  # February follows November in the fiscal year
    with pytest.raises(source.SourceError):
        source.find_atp(tmp_path / "nowhere")


def test_a_missing_file_is_a_clear_error_not_a_crash(tmp_path):
    client = TestClient(create_app(hcplan=PlanStore(path=tmp_path / "missing.xlsb")))
    r = client.get("/api/hcplan/meta")
    assert r.status_code == 503 and "not available" in r.json()["detail"]


# ---- the API ----------------------------------------------------------------------------------------------------
@pytest.fixture()
def client(syn_plan):
    return TestClient(create_app(hcplan=PlanStore(plan=syn_plan)))


def test_api_routes_answer_with_strict_json(client):
    for url in ("/api/hcplan/meta", "/api/hcplan/segments", "/api/hcplan/involuntary", "/api/hcplan/evolution?segment=MU", "/api/hcplan/evolution?segment=Total&country=Portugal", "/api/hcplan/dimension?dim=unit"):
        r = client.get(url)
        assert r.status_code == 200, url
        json.loads(r.text, parse_constant=_not_strict)


def test_api_rejects_what_it_does_not_know(client):
    assert client.get("/api/hcplan/evolution?segment=XX").status_code == 422
    assert client.get("/api/hcplan/dimension?dim=job").status_code == 422
    assert client.get("/api/hcplan/evolution?segment=ATC_ES&country=Portugal").status_code == 404


# ---- the Org Unit L3 filter of the MU ---------------------------------------------------------------------------
def test_the_mu_evolution_can_be_filtered_by_org_unit(client, syn_plan):
    whole = client.get("/api/hcplan/evolution?segment=MU").json()
    assert whole["units"] == ["Alpha", "Beta"]  # the hidden Commercial is not offered
    alpha = client.get("/api/hcplan/evolution?segment=MU&l3=Alpha").json()
    assert alpha["label"] == "MU (SPP) · Alpha" and len(alpha["points"]) == 8
    assert alpha["points"][0]["beg"] == syn_plan.fy_metrics(2027, l3="Alpha")["beg"]
    assert sum(p["tot_j"] for p in alpha["points"]) == pytest.approx(syn_plan.fy_metrics(2027, l3="Alpha")["tot_j"])
    assert sum(p["tot_j"] for p in alpha["points"]) < sum(p["tot_j"] for p in whole["points"])


def test_the_unit_filter_refuses_other_segments_unknown_and_hidden_units(client):
    assert client.get("/api/hcplan/evolution?segment=ATC_ES&l3=Alpha").status_code == 422
    assert client.get("/api/hcplan/evolution?segment=Total&l3=Alpha").status_code == 422
    assert client.get("/api/hcplan/evolution?segment=MU&l3=Nowhere").status_code == 404
    assert client.get("/api/hcplan/evolution?segment=MU&l3=Commercial").status_code == 404  # hidden units are never served


def test_each_unit_opens_into_its_management_levels_that_add_up_to_it(syn_plan):
    rows = syn_plan.dimension("unit")["rows"]
    assert rows and all(r["children"] for r in rows)
    for r in rows:
        for k in ("beg", "end", "org_j", "inorg_j", "tot_a", "promos"):
            assert sum(c["cur"][k] for c in r["children"]) == pytest.approx(r["cur"][k]), (r["label"], k)
            assert sum(c["prior"][k] for c in r["children"]) == pytest.approx(r["prior"][k]), (r["label"], k)
    assert [c["label"] for c in rows[0]["children"]] == ["Analyst"]


def test_levels_and_countries_open_into_their_org_units(syn_plan):
    """A level (or a country) opens into the Org Unit L3 the portal shows; the hidden unit's people stay in the level's total."""
    for dim, kw in (("level", "mlg"), ("country", "country")):
        for r in syn_plan.dimension(dim)["rows"]:
            kids = r["children"]
            assert {k["label"] for k in kids} <= {"Alpha", "Beta"}, (dim, r["label"])  # Commercial is hidden
            for k_ in ("beg", "end", "org_j", "tot_a"):
                hidden = syn_plan.fy_metrics(2027, l3="Commercial", **{kw: r["key"]})[k_]
                assert sum(c["cur"][k_] for c in kids) + hidden == pytest.approx(r["cur"][k_]), (dim, r["label"], k_)
            sizes = [c["cur"]["end"] or c["cur"]["beg"] for c in kids]
            assert sizes == sorted(sizes, reverse=True)


def test_level_groups_run_from_the_most_senior_down(syn_plan):
    from app.hcplan.engine import LEVEL_ORDER

    # a level group that is not in the synthetic data is not listed; the ones that are keep the seniority order
    keys = [r["key"] for r in syn_plan.dimension("level")["rows"]]
    assert keys == sorted(keys, key=LEVEL_ORDER.index)


# ---- Org Unit 2 / Org Unit 3 filters and the ACN Construct (Boslan) line ---------------------------------------------------
def test_boslan_is_a_sixth_line_inside_the_mu_and_not_in_the_total(syn_plan):
    rows = syn_plan.segments()["rows"]
    assert [r["key"] for r in rows][-2:] == ["BOSLAN", "Total"]
    assert seg(syn_plan, "BOSLAN")["memo"] is True and seg(syn_plan, "MU")["memo"] is False
    # in the synthetic export Alpha / Spain is the Boslan org: the line equals that unit, and the Total does not add it twice
    alpha = syn_plan.fy_metrics(syn_plan.fy, l3="Alpha", country="Spain")
    for k in ("beg", "end", "org_j", "vol_a", "inv_a"):
        assert seg(syn_plan, "BOSLAN")["cur"][k] == pytest.approx(alpha[k]), k
    assert seg(syn_plan, "Total")["cur"]["end"] == pytest.approx(sum(r["cur"]["end"] for r in rows if not r["memo"] and r["key"] != "Total"))


def test_boslan_in_one_country(syn_plan):
    assert syn_plan.seg_periods(syn_plan.fy, "BOSLAN", "Spain")[-1]["end"] == pytest.approx(seg(syn_plan, "BOSLAN")["cur"]["end"])
    assert syn_plan.seg_periods(syn_plan.fy, "BOSLAN", "Portugal") == []


def test_org_unit_options_follow_the_segments_and_hide_hidden_units(syn_plan):
    o = syn_plan.org_options()
    assert o["l2"] == ["SPP", "Technology", "Industry and Process"]
    assert o["l3"]["SPP"] == ["Alpha", "Beta"] and "Commercial" not in o["l3"]["SPP"]
    assert o["l3"]["Technology"] == ["ATC Global Network"] and o["l3"]["Industry and Process"] == ["Global Operations"]


def test_org_unit_2_cuts_the_five_segments(syn_plan):
    fy = syn_plan.fy
    assert syn_plan.narrowed(fy, "Total", "SPP")[-1]["end"] == pytest.approx(syn_plan.fy_metrics(fy, seg="MU")["end"])
    tech = syn_plan.narrowed(fy, "Total", "Technology")
    assert tech[-1]["end"] == pytest.approx(seg(syn_plan, "ATC_ES")["cur"]["end"])
    both = sum(syn_plan.narrowed(fy, "Total", l2)[-1]["end"] for l2 in syn_plan.org2_options())
    assert both == pytest.approx(seg(syn_plan, "Total")["cur"]["end"])  # the three Org Unit 2 add up to the Total
    assert not syn_plan.narrowed(fy, "Total", "Technology", None, None, "Portugal")  # no ATC people in Portugal in this export


def test_org_unit_filters_in_the_api(client):
    assert client.get("/api/hcplan/org-options").json()["l2"][0] == "SPP"
    a = client.get("/api/hcplan/evolution?l2=SPP&l3=Alpha").json()
    assert a["label"] == "SPP · Alpha" and a["points"]
    assert client.get("/api/hcplan/evolution?l2=Technology").json()["label"] == "Technology"
    assert client.get("/api/hcplan/evolution?l2=Nowhere").status_code == 404
    assert client.get("/api/hcplan/evolution?l2=SPP&l3=Commercial").status_code == 404  # hidden units are never served
    assert client.get("/api/hcplan/evolution?l2=Technology&country=Portugal").status_code == 404
    b = client.get("/api/hcplan/evolution?segment=BOSLAN").json()
    assert b["label"] == "ACN Construct (Boslan)" and b["points"]
    assert client.get("/api/hcplan/evolution?segment=BOSLAN&l3=Beta").status_code == 422


def test_org_unit_filters_cross_with_the_segment(syn_plan, client):
    fy = syn_plan.fy
    mu_alpha = syn_plan.scoped_periods(fy, "MU", "SPP", "Alpha")
    assert mu_alpha[-1]["end"] == pytest.approx(syn_plan.fy_metrics(fy, l3="Alpha")["end"])
    # Boslan narrowed to the unit that holds it, and to a country
    assert syn_plan.scoped_periods(fy, "BOSLAN", "SPP", "Alpha", "Spain")[-1]["end"] == pytest.approx(seg(syn_plan, "BOSLAN")["cur"]["end"])
    assert syn_plan.org_options()["segments"]["BOSLAN"] == {"l2": "SPP", "l3": ["Alpha"]}
    assert syn_plan.org_options()["segments"]["ATC_ES"] == {"l2": "Technology", "l3": ["ATC Global Network"]}
    with pytest.raises(ValueError):
        syn_plan.scoped_periods(fy, "ATC_ES", "SPP")
    with pytest.raises(ValueError):
        syn_plan.scoped_periods(fy, "MU", None, "Nowhere")
    assert client.get("/api/hcplan/evolution?segment=MU&l2=SPP&l3=Alpha").json()["label"] == "MU (SPP) · Alpha"
    assert client.get("/api/hcplan/evolution?segment=ATC_ES&l2=SPP").status_code == 422
    assert client.get("/api/hcplan/evolution?segment=BOSLAN&l3=Alpha").status_code == 200


def test_level_group_filter_narrows_every_view(syn_plan, client):
    fy = syn_plan.fy
    whole = syn_plan.narrowed(fy, "Total")[-1]["end"]
    # the synthetic export has only Analysts: the filter keeps everything for them and nothing for another level
    assert syn_plan.narrowed(fy, "Total", mlg="Analyst")[-1]["end"] == pytest.approx(whole)
    assert syn_plan.narrowed(fy, "Total", mlg="Manager") == []
    assert syn_plan.org_options()["levels"] == ["Analyst"]
    assert client.get("/api/hcplan/evolution?mlg=Analyst").status_code == 200
    assert client.get("/api/hcplan/evolution?mlg=Nowhere").status_code == 404


def test_the_segments_table_follows_the_filters(syn_plan, client):
    all_rows = syn_plan.selection_segments()["rows"]
    assert {r["key"] for r in all_rows} >= {"MU", "ATC_ES", "GO_PT", "BOSLAN", "Total"}
    spain = syn_plan.selection_segments(country="Spain")
    keys = [r["key"] for r in spain["rows"]]
    assert "GO_PT" not in keys and "ATC_PT" not in keys and "MU" in keys
    total = next(r for r in spain["rows"] if r["key"] == "Total")
    parts = [r for r in spain["rows"] if r["key"] != "Total" and not r["memo"]]
    assert total["cur"]["end"] == pytest.approx(sum(r["cur"]["end"] for r in parts))
    unit = syn_plan.selection_segments("MU", "SPP", "Alpha")
    assert unit["by"] == "segment" and [r["key"] for r in unit["rows"]] == ["MU", "Total"]
    assert unit["rows"][0]["cur"]["end"] == pytest.approx(syn_plan.fy_metrics(syn_plan.fy, l3="Alpha")["end"])
    assert client.get("/api/hcplan/segments?country=Spain").json()["rows"][-1]["key"] == "Total"
    assert client.get("/api/hcplan/segments?segment=ATC_ES&l2=SPP").status_code == 422


def test_spp_opens_the_tables_by_org_unit_3(syn_plan, client):
    for kw in ({"segment": "MU"}, {"l2": "SPP"}):
        v = syn_plan.selection_segments(**kw)
        assert v["by"] == "unit"
        assert [r["key"] for r in v["rows"]] == ["Alpha", "Beta", "Total"]  # the hidden unit is not listed
        total = v["rows"][-1]["cur"]["end"]
        listed = sum(r["cur"]["end"] for r in v["rows"][:-1])
        assert total > listed > 0  # the hidden unit is still inside the Total
        assert total == pytest.approx(syn_plan.fy_metrics(syn_plan.fy, seg="MU")["end"])
    assert syn_plan.selection_segments()["by"] == "segment" and syn_plan.selection_segments(l2="Technology")["by"] == "segment"
    assert syn_plan.selection_segments("MU", country="Portugal")["rows"][0]["key"] == "Beta"
    assert client.get("/api/hcplan/segments?l2=SPP").json()["by"] == "unit"


def test_current_sheet_figures_follow_the_definitions_and_the_filters(syn_plan, client):
    row = next(r for r in syn_plan.selection_segments("MU")["rows"] if r["key"] == "Alpha")["cur"]
    # hires = organic + inorganic, % Org. = (hires - exits) / start
    assert row["tot_j"] == row["org_j"] + row["inorg_j"]
    assert row["pct_net"] == pytest.approx((row["tot_j"] - row["tot_a"]) / row["beg"] * 100)
    whole = next(r for r in syn_plan.selection_segments()["rows"] if r["key"] == "Total")["cur"]
    spain = next(r for r in syn_plan.selection_segments(country="Spain")["rows"] if r["key"] == "Total")["cur"]
    assert spain["tot_j"] < whole["tot_j"]  # the country filter narrows the Current figures
    body = client.get("/api/hcplan/segments?l2=SPP&mlg=Analyst").json()
    assert body["by"] == "unit" and body["rows"][-1]["key"] == "Total" and "pct_net" in body["rows"][-1]["cur"]


def test_selection_rows_carry_the_closed_part_of_the_year(syn_plan):
    for row in syn_plan.selection_segments()["rows"]:
        assert row["act"]["actual_periods"] <= row["cur"]["periods"]
        assert row["act"]["tot_j"] <= row["cur"]["tot_j"] + 1e-9
