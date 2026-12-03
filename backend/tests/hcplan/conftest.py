"""Fixtures of the HC Plan tests: a small synthetic ATP frame (no confidential data) and, when present, the real export."""

from __future__ import annotations

from datetime import date

import pandas as pd
import pytest

from app.hcplan import source
from app.hcplan.engine import Plan
from app.hcplan.source import AtpMeta

MONTHS_FY26 = [(9, 2025), (10, 2025), (11, 2025), (12, 2025), (1, 2026), (2, 2026), (3, 2026), (4, 2026), (5, 2026), (6, 2026), (7, 2026), (8, 2026)]
MONTHS_FY27 = [(9, 2026), (10, 2026), (11, 2026), (12, 2026), (1, 2027), (2, 2027)]
QUARTER_OF = {9: 1, 10: 1, 11: 1, 12: 2, 1: 2, 2: 2, 3: 3, 4: 3, 5: 3, 6: 4, 7: 4, 8: 4}

MU = {"l1": "EMEA Market", "l2": "SPP", "l3": "Alpha", "l6": "Infra & Capital Projects BOSLAN", "country": "Spain"}  # Alpha / Spain is also the Boslan line
MU_PT = {"l1": "EMEA Market", "l2": "SPP", "l3": "Beta", "country": "Portugal"}
HIDDEN = {"l1": "EMEA Market", "l2": "SPP", "l3": "Commercial", "country": "Spain"}
ATC_ES = {"l1": "EMEA Market", "l2": "Technology", "l3": "ATC Global Network", "country": "Spain"}
GO_PT = {"l1": "Global Operations", "l2": "Industry and Process", "l3": "Global Operations", "country": "Portugal"}


def _rows(org: dict, fy: int, months: list[tuple[int, int]], beg: float, flow: dict[str, float], actual_until: tuple[int, int] | None, mlg: str = "Analyst"):
    """One org, one fiscal year: every month moves ``beg`` by joiners - exits; promotions are neutral."""
    out = []
    head = beg
    for m, y in months:
        net = flow.get("org_j", 0) + flow.get("inorg_j", 0) - flow.get("vol_a", 0) - flow.get("inv_a", 0)
        is_actual = actual_until is not None and (y, m) <= (actual_until[1], actual_until[0])
        base = {"dtype": "Actuals" if is_actual else "Forecast", "fy": fy, "q": QUARTER_OF[m], "mon": pd.Timestamp(year=y, month=m, day=1), **org, "mlg": mlg}
        out.append({**base, "metric": "Beginning FTE", "value": head})
        out.append({**base, "metric": "Ending FTE", "value": head + net})
        for key, metric in (("org_j", "Organic Joiners"), ("inorg_j", "Inorganic Joiners"), ("vol_a", "Voluntary Attrition"), ("inv_a", "Involuntary Attrition"), ("promos", "Promotions In")):
            if flow.get(key):
                out.append({**base, "metric": metric, "value": flow[key]})
        head += net
    return out, head


def quarter_rows(org: dict, fy: int, q: int, beg: float, flow: dict[str, float], mlg: str = "Analyst"):
    """A quarter that comes as one «All Months» row per metric (Q3 and Q4 of the plan in the real export)."""
    net = flow.get("org_j", 0) + flow.get("inorg_j", 0) - flow.get("vol_a", 0) - flow.get("inv_a", 0)
    base = {"dtype": "Forecast", "fy": fy, "q": q, "mon": pd.NaT, **org, "mlg": mlg}
    out = [{**base, "metric": "Beginning FTE", "value": beg}, {**base, "metric": "Ending FTE", "value": beg + net}]
    for key, metric in (("org_j", "Organic Joiners"), ("inorg_j", "Inorganic Joiners"), ("vol_a", "Voluntary Attrition"), ("inv_a", "Involuntary Attrition"), ("promos", "Promotions In")):
        if flow.get(key):
            out.append({**base, "metric": metric, "value": flow[key]})
    return out, beg + net


def synthetic_frame() -> pd.DataFrame:
    rows: list[dict] = []
    # (org, FY26 start, FY26 monthly flow, FY27 monthly flow, FY27 quarterly flow for Q3 and Q4)
    spec = [
        (MU, 100.0, {"org_j": 3, "vol_a": 1, "inv_a": 0.5, "promos": 1}, {"org_j": 2, "inorg_j": 1, "vol_a": 2, "inv_a": 1, "promos": 1}, {"org_j": 5, "vol_a": 5, "inv_a": 2, "promos": 3}),
        (MU_PT, 40.0, {"org_j": 1, "vol_a": 0.5, "promos": 1}, {"org_j": 1, "vol_a": 1, "inv_a": 2, "promos": 0}, {"org_j": 2, "vol_a": 2, "inv_a": 2, "promos": 1}),
        (HIDDEN, 10.0, {"org_j": 1}, {"org_j": 1, "vol_a": 1}, {"org_j": 1, "vol_a": 1}),
        (ATC_ES, 60.0, {"org_j": 2, "vol_a": 1, "inv_a": 1, "promos": 1}, {"org_j": 1, "vol_a": 2, "inv_a": 0.5, "promos": 1}, {"org_j": 3, "vol_a": 3, "inv_a": 1, "promos": 2}),
        (GO_PT, 80.0, {"org_j": 2, "vol_a": 1, "inv_a": 1, "promos": 1}, {"org_j": 1, "vol_a": 1, "inv_a": 5, "promos": 0}, {"org_j": 2, "vol_a": 2, "inv_a": 6, "promos": 1}),
    ]
    for org, start, f26, f27, fq in spec:
        r, head = _rows(org, 2026, MONTHS_FY26, start, f26, (8, 2026))
        rows += r
        r, head = _rows(org, 2027, MONTHS_FY27, head, f27, (10, 2026))  # actuals through October 2026
        rows += r
        for q in (3, 4):
            r, head = quarter_rows(org, 2027, q, head, fq)
            rows += r
    df = pd.DataFrame(rows)
    for col in ("l5", "l6"):  # the deeper org levels the export carries; most rows have none
        if col not in df:
            df[col] = ""
        df[col] = df[col].fillna("")
    return df


def synthetic_plan() -> Plan:
    meta = AtpMeta("synthetic.xlsb", 2027, date(2026, 11, 20), 2026)
    return Plan(synthetic_frame(), meta)


@pytest.fixture(scope="session")
def syn_plan() -> Plan:
    return synthetic_plan()


@pytest.fixture(scope="session")
def real_plan() -> Plan:
    """The real export, read once; skips with an explicit reason when it is missing."""
    try:
        path = source.find_atp()
    except source.SourceError as e:
        pytest.skip(f"SKIPPED (not passed): {e}")
    if not path.exists():
        pytest.skip(f"SKIPPED (not passed): ATP export not found: {path}")
    return Plan(source.read_frame(path), source.meta_of(path))
