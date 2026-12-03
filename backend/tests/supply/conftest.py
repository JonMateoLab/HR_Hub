"""Fixtures of the Supply & Demand tests: small synthetic frames (no confidential data) and, when present, the real files."""

from __future__ import annotations

import pandas as pd
import pytest

from app.supply import source
from app.supply.engine import SupplyDemand


def people(month_end: str, rows: list[tuple]) -> pd.DataFrame:
    """rows: (l2, l3, l4, level, country, status, ae, count)."""
    out = []
    for l2, l3, l4, level, country, status, ae, n in rows:
        out += [{"snap": pd.Timestamp(month_end), "level": level, "l2": l2, "l3": l3, "l4": l4, "country": country, "status": status, "ae": ae, "lta": ae == "Long Term Available"}] * n
    return pd.DataFrame(out)


def roles(month_end: str, rows: list[tuple]) -> pd.DataFrame:
    """rows: (l3, level, country, client, status, sold, overdue, count)."""
    out = []
    for l3, level, country, client, status, sold, overdue, n in rows:
        out += [{"snap": pd.Timestamp(month_end), "pl2": "SPP", "status": status, "sold": sold, "overdue": overdue, "overdue_days": None, "l3": l3, "country": country, "level": level, "client": client, "priority": "Normal"}] * n
    return pd.DataFrame(out)


NOW, COMING, NOT = "Now Staffable", "Coming Staffable", "Not Staffable"
LTA = "Long Term Available"

SUPPLY_OCT = [
    ("SPP", "Alpha", "A1", "Analyst", "Spain", NOT, None, 60),
    ("SPP", "Alpha", "A1", "Analyst", "Spain", NOW, None, 10),
    ("SPP", "Alpha", "A2", "Manager", "Spain", NOW, LTA, 5),
    ("SPP", "Alpha", "A2", "Manager", "Spain", COMING, None, 2),
    ("SPP", "Alpha", "A2", "Manager", "Spain", NOT, None, 13),
    ("SPP", "Beta", "B1", "Consultant", "Portugal", NOT, None, 40),
    ("SPP", "Beta", "B1", "Consultant", "Portugal", NOW, LTA, 8),
    ("SPP", "Commercial", "C1", "Manager", "Spain", NOT, None, 10),
    ("Technology", "ATC Global Network", "T1", "Analyst", "Spain", NOW, None, 20),
    ("Technology", "ATC Global Network", "T1", "Analyst", "Spain", NOT, None, 30),
]
SUPPLY_SEP = [("SPP", "Alpha", "A1", "Analyst", "Spain", NOT, None, 80), ("SPP", "Beta", "B1", "Consultant", "Portugal", NOT, None, 40)]

DEMAND_OCT = [
    ("Alpha", "Analyst", "Spain", "BBVA", "Open - New", True, False, 10),
    ("Alpha", "Analyst", "Spain", "BBVA", "Open - In Process", False, True, 4),
    ("Alpha", "Manager", "Spain", "SANTANDER", "Open - In Process", True, False, 6),
    ("Alpha", "Manager", "Spain", "SANTANDER", "On-Hold", True, False, 3),
    ("Alpha", "Manager", "Spain", "SANTANDER", "Filled", False, False, 7),
    ("Beta", "Consultant", "Portugal", "EDP", "Open - Need Project Feedback", False, False, 5),
    ("Beta", "Consultant", "Portugal", "EDP", "Open - Confirming Candidate", True, True, 2),
    ("Beta", "Consultant", "Portugal", "EDP", "Cancelled", True, False, 4),
    ("Commercial", "Manager", "Spain", "BBVA", "Open - New", True, False, 9),
]
DEMAND_SEP = [("Alpha", "Analyst", "Spain", "BBVA", "Open - New", True, False, 8), ("Alpha", "Analyst", "Spain", "BBVA", "Open - New", False, False, 5)]

HISTORY = {
    "note": "approximate",
    "scopes": {
        "SPP": {"months": ["2026-07", "2026-08", "2026-09"], "sold": [100, 110, 999], "not_sold": [50, 60, 999]},
        "country:Spain": {"months": ["2026-08"], "sold": [70], "not_sold": [30]},
    },
}


@pytest.fixture()
def eng() -> SupplyDemand:
    frames = {
        "supply": {"2026-09": people("2026-09-30", SUPPLY_SEP), "2026-10": people("2026-10-31", SUPPLY_OCT)},
        "demand": {"2026-09": roles("2026-09-30", DEMAND_SEP), "2026-10": roles("2026-10-31", DEMAND_OCT)},
    }
    return SupplyDemand(frames, history=HISTORY)


REAL_DIR = source.SOURCES_DIR


@pytest.fixture(scope="session")
def real_eng():
    """Both kinds of file, so the Demand engine stays covered even though the portal reads Supply only."""
    found = source.candidates(REAL_DIR)
    if not (found["supply"] and found["demand"]):
        pytest.skip(f"No Availability and Demand files in {REAL_DIR}")
    frames, files = source.load(REAL_DIR, kinds=("supply", "demand"))
    return SupplyDemand(frames, files)
