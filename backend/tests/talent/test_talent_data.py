"""Talent Acquisition on the REAL October file. Skipped with an explicit reason when ``Datos Dashboard Octubre.xlsx`` is not in the usual folder.

The figures are those the engine's definitions (the dashboard's) give on that file; they are pinned so a change of definition is noticed.
"""

from __future__ import annotations

import json
from datetime import date

import pytest

from app.talent import ask

pytestmark = pytest.mark.data


def test_report_date_is_the_month_end_of_the_last_candidate_change(real_eng):
    assert real_eng.dates["2026-10"] == date(2026, 10, 31)


def test_positions_october(real_eng):
    k = real_eng.recruiting_view("2026-10")["kpi"]
    assert (k["open"], k["frozen"], k["canceled"], k["filled"]) == (1200, 62, 729, 1065)
    assert (k["joiners"], k["committed"], k["open_reqs"], k["open_overdue"]) == (730, 335, 1392, 73)


def test_pipeline_october(real_eng):
    p = real_eng.recruiting_view("2026-10")["pipeline"]["kpi"]
    assert (p["total"], p["in_process"], p["rejected"], p["declined"], p["offer_rejected"]) == (8318, 2009, 4655, 429, 160)
    assert p["offers"] == 730 + 335 + 160


def test_the_tables_add_up_to_the_totals(real_eng):
    v = real_eng.recruiting_view("2026-10")
    total = v["kpi"]["total_positions"]
    for d in v["dims"]:
        assert d["total"]["total"] == total, d["title"]
        shown = sum(r["total"] for r in d["rows"]) + (d["remaining"]["total"] if d["remaining"] else 0)
        assert shown <= total  # hidden units are only inside the total
    assert v["dims"][0]["hidden_inside"] and len(v["dims"][1]["rows"]) == 10 and v["dims"][1]["remaining"]["label"].startswith("Remaining")


def test_org_unit_names_carry_no_leader(real_eng):
    text = json.dumps(real_eng.recruiting_view(None)) + json.dumps(real_eng.options())
    assert "(" not in json.dumps([d["rows"] for d in real_eng.recruiting_view(None)["dims"]]) and "Macchi" not in text


def test_people_are_not_named_anywhere(real_eng):
    text = json.dumps([real_eng.recruiting_view(None), real_eng.options(), real_eng.meta_view()])
    assert "Moñino" not in text and "@" not in text


@pytest.mark.parametrize("q", ["How many positions are open?", "Open positions by Org Unit L3", "How many joiners do we have and where do they come from?", "¿Por qué se rechazan las ofertas?", "How many open positions in Digital Core?"])
def test_ask_answers_on_the_real_file(real_eng, q):
    assert ask.answer(q, real_eng)["outcome"] == "verified"
