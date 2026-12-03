"""Supply & Demand on the REAL October files. Skipped with an explicit reason when the files are not in ``supply-demand/``.

The figures are those the engine's definitions give on the 31 Oct 2026 files; they are pinned so a change of definition is noticed.
"""

from __future__ import annotations

import pytest

from app.supply import ask

pytestmark = pytest.mark.data


def test_supply_october(real_eng):
    v = real_eng.supply_view("2026-10")
    k = v["kpi"]
    assert (k["hc"], k["now"], k["coming"], k["total"], k["lta"]) == (9770, 1024, 107, 1131, 254)
    assert sum(r["hc"] for r in v["by_level"]) == k["hc"]  # every person has a level group
    assert [r["label"] for r in v["by_level"]][:2] == ["Accenture Leadership", "Senior Manager"]


def test_levels_of_supply_add_up_by_status(real_eng):
    by = {r["label"]: r for r in real_eng.supply_view("2026-10")["by_level"]}
    assert (by["Consultant"]["hc"], by["Consultant"]["now"], by["Consultant"]["coming"]) == (3406, 350, 35)
    assert (by["Manager"]["hc"], by["Manager"]["now"]) == (1117, 140)


def test_demand_october(real_eng):
    v = real_eng.demand_view("2026-10")
    k = v["kpi"]
    assert (k["open"], k["sold"], k["not_sold"], k["overdue"], k["on_hold"], k["roles"]) == (1953, 1407, 546, 60, 205, 3896)
    assert {s["label"]: s["roles"] for s in v["statuses"]}["Filled"] == 816
    assert sum(s["roles"] for s in v["statuses"]) == 3896


def test_demand_history_precedes_the_files(real_eng):
    t = real_eng.demand_view("2026-10")["trend"]
    assert t[0]["month"] == "2025-09" and t[0]["source"] == "history" and t[-1]["source"] == "files"
    assert len(t) == 13


def test_people_are_not_named_anywhere(real_eng):
    """Aggregates only: no row of a view carries a person's name."""
    import json

    text = json.dumps([real_eng.supply_view(None), real_eng.demand_view(None)])
    assert "Moñino" not in text and "@" not in text


@pytest.mark.parametrize(
    "q",
    ["How many people are staffable now?", "Open demand by Org Unit L3", "Who are the top clients by open demand?", "How many LTA in Digital Core?", "¿Cuántos roles vencidos hay en Song?"],
)
def test_ask_answers_on_the_real_files(real_eng, q, monkeypatch):
    monkeypatch.setattr(ask, "DEMAND_IN_ASK", True)
    assert ask.answer(q, real_eng)["outcome"] == "verified"
