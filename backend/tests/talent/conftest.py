"""Fixtures of the Talent Acquisition tests: a small synthetic Recruiting frame (no confidential data) and, when present, the real file."""

from __future__ import annotations

from datetime import date

import pandas as pd
import pytest

from app.talent import source
from app.talent.engine import Talent

REPORT = date(2026, 10, 31)
ORG = {"Alpha": ("EMEA Market", "SPP"), "Beta": ("Reinvention Services", "Technology"), "Commercial": ("EMEA Market", "SPP")}


def reqs(rows: list[tuple]) -> list[dict]:
    """rows: (status, pos, l3, skill, level, country, city, start_date, status_date, count)."""
    out = []
    for status, pos, l3, skill, level, country, city, sd, rd, n in rows:
        out += [{"kind": "D", "status": status, "pos": pos, "l1": ORG[l3][0], "l2": ORG[l3][1], "l3": l3, "skill": skill, "level": level, "country": country, "city": city, "sd": pd.Timestamp(sd) if sd else pd.NaT, "rd": pd.Timestamp(rd) if rd else pd.NaT, "source": None, "reason": None, "ext": None, "changed": pd.NaT}] * n
    return out


def cands(rows: list[tuple]) -> list[dict]:
    """rows: (status, l3, level, country, start_date, source, reason, count)."""
    out = []
    for status, l3, level, country, sd, src, reason, n in rows:
        out += [{"kind": "C", "status": status, "pos": 0, "l1": ORG[l3][0], "l2": ORG[l3][1], "l3": l3, "skill": "SAP", "level": level, "country": country, "city": "Madrid", "sd": pd.Timestamp(sd) if sd else pd.NaT, "rd": pd.NaT, "source": src, "reason": reason, "ext": "External", "changed": pd.Timestamp("2026-10-27")}] * n
    return out


def frame(rows: list[dict]) -> pd.DataFrame:
    df = pd.DataFrame(rows)
    for c in ("status", "level", "country", "l1", "l2", "l3", "skill", "city", "source", "reason", "ext", "kind"):
        df[c] = df[c].astype("category")
    return df


DEMAND = [
    # status, pos, l3, skill, level, country, city, start, status date, n
    ("Open", 2, "Alpha", "SAP", "11-Analyst", "Spain", "Madrid", "2026-10-15", "2026-10-01", 5),  # 10 positions, start date passed
    ("Open", 1, "Alpha", "SAP", "7-Manager", "Spain", "Madrid", "2026-12-01", "2026-06-01", 4),  # 4 positions, 150 days old
    ("Open", 3, "Beta", "AI", "11-Analyst", "Portugal", "Lisbon", "2026-11-30", "2026-10-20", 2),  # 6 positions
    ("Open", 0, "Beta", "AI", "11-Analyst", "Portugal", "Lisbon", None, "2026-10-20", 3),  # no positions, still requisitions
    ("Frozen", 2, "Alpha", "SAP", "7-Manager", "Spain", "Madrid", "2026-09-30", "2026-08-01", 3),  # 6 positions, 1 req overdue
    ("Closed", 1, "Beta", "AI", "11-Analyst", "Portugal", "Lisbon", None, "2026-05-01", 8),  # 8 canceled
    ("Open", 5, "Commercial", "SAP", "7-Manager", "Spain", "Madrid", "2026-12-01", "2026-10-10", 1),  # hidden unit: 5 positions
]
CANDS = [
    ("Joiners", "Alpha", "11-Analyst", "Spain", "2026-09-14", "Job Boards", None, 6),
    ("Joiners", "Alpha", "11-Analyst", "Spain", "2026-10-05", "From A Person", None, 4),
    ("Joiners", "Beta", "11-Analyst", "Portugal", "2026-08-03", "Job Boards", None, 2),  # before the fiscal year: the «≤» bucket
    ("Committed Accept", "Alpha", "7-Manager", "Spain", "2026-10-20", None, None, 3),  # start date already passed: counted next month
    ("Committed Accept", "Beta", "11-Analyst", "Portugal", "2027-01-11", None, None, 2),
    ("Rejected Offer", "Alpha", "11-Analyst", "Spain", None, None, "Compensation or benefits Insufficient", 3),
    ("Rejected Offer", "Alpha", "11-Analyst", "Spain", None, None, "Recruiting process too long", 1),
    ("Screen", "Alpha", "11-Analyst", "Spain", None, None, None, 10),
    ("Interview", "Beta", "11-Analyst", "Portugal", None, None, None, 6),
    ("Rejected", "Alpha", "11-Analyst", "Spain", None, None, "Does Not Meet Job Requirements", 20),
    ("Declined", "Beta", "7-Manager", "Portugal", None, None, None, 2),
    ("Screen", "Commercial", "7-Manager", "Spain", None, None, None, 5),  # hidden unit
]


@pytest.fixture()
def eng() -> Talent:
    f = frame(reqs(DEMAND) + cands(CANDS))
    return Talent({"2026-10": f}, {"2026-10": REPORT})


@pytest.fixture()
def two_months() -> Talent:
    oct_ = frame(reqs(DEMAND) + cands(CANDS))
    sep = frame(reqs([("Open", 1, "Alpha", "SAP", "11-Analyst", "Spain", "Madrid", "2026-10-15", "2026-09-01", 7)]) + cands([("Joiners", "Alpha", "11-Analyst", "Spain", "2026-09-14", "Job Boards", None, 3)]))
    return Talent({"2026-09": sep, "2026-10": oct_}, {"2026-09": date(2026, 9, 30), "2026-10": REPORT})


@pytest.fixture(scope="session")
def real_eng():
    if not source.candidates():
        pytest.skip(f"No «Datos Dashboard <month>.xlsx» in {source.SOURCES_DIR}")
    from app.talent.store import TalentStore

    return TalentStore().get()
