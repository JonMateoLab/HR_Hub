"""The Partners sheet: open demand, joiners and committed accepts against the ATP, by unit and quarter (synthetic data)."""

from __future__ import annotations

from datetime import date

import pandas as pd
import pytest

from app.talent import partners

AS_OF = date(2026, 10, 31)


def row(kind, status, l3, sd, pos=0, level="11-Analyst", country="Spain", jtype="Experienced", k=False, l4="Team A", skill="SAP"):
    return {
        "kind": kind, "status": status, "pos": pos, "l1": "EMEA Market", "l2": "SPP", "l3": l3, "l4": l4, "skill": skill, "level": level,
        "country": country, "jtype": jtype, "k": k, "sd": pd.Timestamp(sd) if sd else pd.NaT,
    }


@pytest.fixture()
def frame() -> pd.DataFrame:
    rows = (
        [row("D", "Open", "Digital Core", "2026-10-15", pos=2)] * 3  # 6 open in Q1
        + [row("D", "Open", "Digital Core", "2026-12-10", pos=4, k=True, level="7-Manager")]  # Q2, 10K/15K and ExTeam
        + [row("D", "Open", "Digital Core", "2028-01-01", pos=1)]  # after the year: Q4
        + [row("D", "Open", "Digital Core", "2026-07-01", pos=9)]  # before the year: left out
        + [row("D", "Open", "Digital Core", None, pos=3)]  # no date: left out
        + [row("D", "Frozen", "Digital Core", "2026-10-15", pos=7)]  # not open
        + [row("C", "Joiners", "Digital Core", "2026-09-14", jtype="Entry Level")] * 4
        + [row("C", "Committed Accept", "Digital Core", "2027-01-11", jtype="Apprentice", level="6-Senior Manager")] * 2
        + [row("C", "Joiners", "Digital Core", "2026-08-03")]  # before the year: left out
        + [row("C", "Joiners", "Commercial", "2026-10-05")] * 2  # a hidden unit: in the totals, not listed
        + [row("D", "Open", "Industry and Enterprise", "2026-11-02", pos=5, country="Portugal")]
    )
    df = pd.DataFrame(rows)
    df["pos"] = df["pos"].astype(int)
    return df


def view(frame, plan=None, **kw):
    return partners.view(frame, AS_OF, "Oct 2026", plan, **kw)


def test_the_figures_follow_the_definitions(frame):
    v = view(frame, None)
    k = v["kpi"]
    assert k["o"] == 6 + 4 + 1 + 5  # open requisitions' positions in the year; after it counts in Q4; no date or before it, out
    assert k["j"] == 4 + 2 and k["c"] == 2 and k["covered"] == 8  # the joiner before the year is out; the hidden unit's two are in
    assert k["ok"] == 4 and k["oe"] == 4 and k["ce"] == 2 and k["jk"] == 0
    assert [r["q"] for r in v["by_quarter"]["rows"]] == ["Q1", "Q2", "Q3", "Q4"]
    q = {r["q"]: r for r in v["by_quarter"]["rows"]}
    assert q["Q1"]["o"] == 6 + 5 and q["Q2"]["o"] == 4 and q["Q4"]["o"] == 1 and q["Q2"]["c"] == 2


def test_a_hidden_unit_is_not_listed_but_is_in_the_totals(frame):
    v = view(frame, None)
    names = [r["unit"] for r in v["by_unit"]["rows"]]
    assert "Commercial" not in names and "Digital Core" in names and v["by_unit"]["hidden_inside"]
    assert v["by_unit"]["total"]["j"] == 6
    with pytest.raises(LookupError):
        view(frame, None, l3="Commercial")


def test_entry_vs_expert_uses_the_job_type(frame):
    e = {r["unit"]: r for r in view(frame, None)["by_unit"]["rows"]}["Digital Core"]["entry"]
    assert e["j"] == {"E": 4, "A": 0, "X": 0}  # the committed accepts are not in this split, as in the dashboard and e["o"]["X"] == 6 + 4 + 1


def test_filters_cut_the_rows_and_one_unit_opens_its_detail(frame):
    pt = view(frame, None, country="Portugal")
    assert pt["kpi"]["o"] == 5 and pt["kpi"]["j"] == 0
    dc = view(frame, None, l3="Digital Core")
    assert dc["detail"]["by_l4"][0]["label"] == "Team A" and dc["detail"]["by_skill"][0]["label"] == "SAP"
    assert view(frame, None)["detail"] is None


def test_without_the_plan_the_atp_is_missing_not_invented(frame):
    v = view(frame)
    assert v["plan_available"] is False and v["kpi"]["atp"] is None and v["by_quarter"]["rows"][0]["atp"] is None


def test_the_atp_comes_from_the_plan_by_unit_country_and_quarter(frame):
    keys = {"l1": "EMEA Market", "l2": "SPP", "l3": "Digital Core"}
    plan = pd.DataFrame(
        [
            {**keys, "country": "Spain", "q": "Q1", "atp": 100.0, "at": 30.0, "h26": 50.0},
            {**keys, "country": "Portugal", "q": "Q1", "atp": 20.0, "at": 0.0, "h26": 5.0},
            {**keys, "country": "Spain", "q": "Q2", "atp": 40.0, "at": 10.0, "h26": 0.0},
        ]
    )
    v = view(frame, plan)
    assert v["plan_available"] and v["kpi"]["atp"] == 160 and v["by_quarter"]["rows"][0]["atp"] == 120 and v["by_quarter"]["total"]["h26"] == 55
    assert view(frame, plan, country="Spain")["kpi"]["atp"] == 140
    assert view(frame, plan, l2="SPP")["kpi"]["at"] == 40
    sk = view(frame, plan, skill="SAP")
    assert sk["atp_on"] is False and sk["kpi"]["atp"] is None  # the plan has no skill


def test_the_whole_file_is_in_by_default_and_the_filters_narrow_it(frame):
    other = frame.iloc[[0]].copy()
    other["l1"], other["l2"], other["l3"] = "Reinvention Services", "Technology", "ATC Global Network"
    both = pd.concat([frame, other], ignore_index=True)
    names = [r["unit"] for r in view(both)["by_unit"]["rows"]]
    assert "ATC Global Network" in names and "Digital Core" in names
    assert [r["unit"] for r in view(both, l1="EMEA Market")["by_unit"]["rows"]].count("ATC Global Network") == 0
    assert view(both, l2="Technology")["kpi"]["o"] == 2


def test_the_api_serves_the_sheet(eng):
    from fastapi.testclient import TestClient

    from app.cargable.api import create_app
    from app.talent.store import TalentStore

    client = TestClient(create_app(talent=TalentStore(engine=eng)))
    r = client.get("/api/talent/partners")
    assert r.status_code == 200 and "by_unit" in r.json()
    assert client.get("/api/talent/partners?l3=Nowhere").status_code == 404
    assert client.get("/api/talent/partners?l2=Beta").status_code in (200, 404)
