"""The HC Plan on the REAL ATP export. Skipped with an explicit reason when the file is not next to the repo.

The FY26 actuals reproduce, figure by figure, the HC Plan dashboard the TP&O team built from the 20 Oct export (they are closed
actuals, so a later export gives the same numbers); the plan year is checked for internal consistency.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.cargable.api import create_app
from app.hcplan import ask
from app.hcplan.store import PlanStore

pytestmark = pytest.mark.data

# segment -> (start, end, organic, inorganic, voluntary, involuntary, promotions) of FY26, from the dashboard
FY26 = {
    "MU": (9184, 10307, 2008, 648, 1277, 261, 1560),
    "ATC_ES": (3722, 3874, 498, 0, 308, 72, 613),
    "ATC_PT": (1634, 1630, 295, 0, 259, 10, 268),
    "GO_ES": (3357, 3091, 283, 11, 303, 194, 343),
    "GO_PT": (3350, 2989, 737, 0, 446, 171, 226),
}


def seg(plan, key):
    return next(r for r in plan.segments()["rows"] if r["key"] == key)


@pytest.mark.parametrize("key", list(FY26))
def test_fy26_reproduces_the_dashboard(real_plan, key):
    p = seg(real_plan, key)["prior"]
    got = tuple(round(p[k]) for k in ("beg", "end", "org_j", "inorg_j", "vol_a", "inv_a", "promos"))
    assert got == FY26[key], key


def test_the_total_of_fy26_is_the_five_segments_added(real_plan):
    t = seg(real_plan, "Total")["prior"]
    assert round(t["beg"]) == sum(v[0] for v in FY26.values()) and round(t["end"]) == sum(v[1] for v in FY26.values())


def test_the_plan_year_starts_where_the_year_before_ended(real_plan):
    for key in FY26:
        r = seg(real_plan, key)
        assert r["cur"]["beg"] == pytest.approx(r["prior"]["end"], abs=0.5), key


def test_the_year_closes_its_own_arithmetic(real_plan):
    """End = start + joiners - exits - non-regular exits and other movements: it cannot drift far from joiners minus exits."""
    for key in FY26:
        c = seg(real_plan, key)["cur"]
        assert abs(c["end"] - (c["beg"] + c["tot_j"] - c["tot_a"])) <= 0.2 * c["beg"], key


def test_the_export_says_which_months_are_actual(real_plan):
    meta = real_plan.meta_view()
    assert meta["fy_label"] == "FY27" and meta["as_of"] == "2026-11-20"
    assert meta["actuals_through"] == "Oct 2026"
    assert [p["label"] for p in meta["periods"]][-2:] == ["Q3", "Q4"]


def test_the_units_add_up_to_the_mu_minus_the_hidden_ones(real_plan):
    d = real_plan.dimension("unit")
    listed = sum(r["cur"]["tot_j"] for r in d["rows"])
    assert listed <= d["total"]["cur"]["tot_j"]
    assert "Commercial" not in [r["label"] for r in d["rows"]]
    assert sum(r["cur"]["beg"] for r in real_plan.dimension("country")["rows"]) == pytest.approx(d["total"]["cur"]["beg"], abs=0.5)


def test_the_involuntary_table_matches_the_segments(real_plan):
    inv = real_plan.involuntary_by_country()["rows"][-1]
    assert inv["cur"] == pytest.approx(seg(real_plan, "Total")["cur"]["inv_a"], abs=0.5)
    assert inv["prior"] == pytest.approx(seg(real_plan, "Total")["prior"]["inv_a"], abs=0.5)


def test_ask_gives_the_same_figures_as_the_pages(real_plan):
    a = ask.answer("How many joiners are planned by segment?", real_plan)
    t = next(c for c in a["components"] if c["type"] == "table")
    mu = next(r for r in t["rows"] if r["label"] == "MU (SPP)")
    assert mu["values"]["FY27"]["value"] == pytest.approx(seg(real_plan, "MU")["cur"]["tot_j"])
    hc = ask.answer("How many people do we have?", real_plan)
    assert hc["verified"]


def test_the_api_serves_the_real_export(real_plan):
    c = TestClient(create_app(hcplan=PlanStore(plan=real_plan)))
    assert c.get("/api/hcplan/segments").status_code == 200
    assert c.get("/api/hcplan/evolution?segment=GO_PT").json()["points"][0]["label"] == "Sep 2026"


def test_real_units_open_into_levels_that_add_up(real_plan):
    for r in real_plan.dimension("unit")["rows"]:
        assert r["children"], r["label"]
        for k in ("beg", "end", "org_j", "inorg_j", "tot_a"):
            assert sum(c["cur"][k] for c in r["children"]) == pytest.approx(r["cur"][k], abs=0.5), (r["label"], k)


def test_va_joiners_are_the_inorganic_ones_and_sit_in_digital_core(real_plan):
    rows = {r["label"]: r for r in real_plan.dimension("unit")["rows"]}
    assert round(rows["Digital Core"]["cur"]["inorg_j"]) == 255  # the Keepler arrival
    assert round(rows["Digital Core"]["cur"]["org_j"]) == 461
    assert rows["Cybersecurity"]["cur"]["inorg_j"] == 0


def test_a_unit_opens_its_levels_from_the_most_senior_down(real_plan):
    from app.hcplan.engine import LEVEL_ORDER

    for r in real_plan.dimension("unit")["rows"]:
        keys = [c["key"] for c in r["children"]]
        assert keys == sorted(keys, key=LEVEL_ORDER.index), r["label"]
    digital = next(r for r in real_plan.dimension("unit")["rows"] if r["label"] == "Digital Core")
    assert [c["label"] for c in digital["children"]] == ["Managing Director", "Senior Manager", "Manager", "Consultant", "Analyst", "Associate"]


# ---- the questions that once failed, on the real export ------------------------------------------------------------
def test_real_managers_in_digital_core(real_plan):
    a = ask.answer("¿Cuántos Managers hay en Digital Core?", real_plan)
    row = next(c for c in a["components"] if c["type"] == "table")["rows"][0]
    assert row["label"] == "Manager · Digital Core"
    want = real_plan.fy_metrics(2027, l3="Digital Core", mlg="Manager")["end"]
    assert row["values"]["End FY27 (plan)"]["value"] == pytest.approx(want)


def test_real_keepler_is_refused_and_va_is_digital_core(real_plan):
    assert ask.answer("joiners de Keepler", real_plan)["outcome"] == "unsupported"
    a = ask.answer("How many joiners from V&A in Digital Core?", real_plan)
    row = next(c for c in a["components"] if c["type"] == "table")["rows"][0]
    assert round(row["values"]["FY27"]["value"]) == 255


def test_real_october_exits_match_the_evolution(real_plan):
    a = ask.answer("¿Cuántas bajas hubo en octubre?", real_plan)
    row = next(c for c in a["components"] if c["type"] == "table")["rows"][0]
    want = next(p for p in real_plan.total_periods(real_plan.fy) if p["label"] == "Oct 2026")["tot_a"]
    assert row["values"]["Exits"]["value"] == pytest.approx(want)


def test_real_by_level_inside_a_unit_is_ordered_by_seniority(real_plan):
    a = ask.answer("headcount by level in Digital Core", real_plan)
    t = next(c for c in a["components"] if c["type"] == "table")
    assert [r["label"] for r in t["rows"]] == ["Managing Director", "Senior Manager", "Manager", "Consultant", "Analyst", "Associate"]


def test_real_why_do_consultants_of_digital_core_increase(real_plan):
    """The question that once got no answer: +256, explained by promotions in, V&A joiners and organic joiners."""
    a = ask.answer("Por que incrementa mucho los consultanst de Digital Core?", real_plan)
    assert a["verified"] and "Consultant · Digital Core grows by 256" in a["answer_md"]
    assert "net promotions in +206 (343 in, 137 out)" in a["answer_md"] and "joiners from V&A +146" in a["answer_md"]
    t = next(c for c in a["components"] if c["type"] == "table")
    v = [r["values"]["FY27"]["value"] for r in t["rows"]]
    assert v[0] + sum(v[1:-1]) == pytest.approx(v[-1], abs=0.01)  # the bridge closes
    assert round(v[0]) == 1461 and round(v[-1]) == 1717


def test_real_level_groups_in_seniority_order_and_open_into_units(real_plan):
    d = real_plan.dimension("level")
    labels = [r["label"] for r in d["rows"]]
    wanted = ["Senior Managing Director", "Managing Director", "Senior Manager", "Manager", "Consultant", "Analyst", "Associate"]
    assert [x for x in labels if x in wanted] == [x for x in wanted if x in labels]  # the order the team asked for
    assert labels[-1] == "Not applicable" if "Not applicable" in labels else True
    consultant = next(r for r in d["rows"] if r["label"] == "Consultant")
    assert consultant["children"] and "Commercial" not in [c["label"] for c in consultant["children"]]
    digital = next(c for c in consultant["children"] if c["label"] == "Digital Core")
    assert round(digital["cur"]["end"]) == 1717  # the same figure the unit view gives for Consultant in Digital Core


def test_real_countries_open_into_units(real_plan):
    d = real_plan.dimension("country")
    spain = next(r for r in d["rows"] if r["label"] == "Spain")
    assert spain["children"]
    unit_total = sum(c["cur"]["end"] for c in spain["children"])
    assert 0 < unit_total <= spain["cur"]["end"] + 0.5
