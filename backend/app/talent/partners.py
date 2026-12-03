"""The «Partners» sheet of Talent Acquisition: open demand, joiners and committed accepts against the ATP, by Org Unit L3 (the
Reinvention Partners and every other unit of the file), quarter, Org Unit L4 and skill. Deterministic, no LLM.

Definitions, from the team's «Reinvention Partners FY27» dashboard and applied to the monthly Recruiting file:

* **Perimeter**: every Org Unit and country of the file; the left filters (Org Unit L1 > L2 > L3, country, skill, level) narrow
  it. Org Units in ``hidden_units.yaml`` are not listed, but they are inside every total. The table lists the 25 units with the
  most ATP (or, without ATP, the most demand); the rest are inside the totals.
* **FY27** = the fiscal year of the report date. **Open demand** = positions of the requisitions in status *Open* whose start
  date is in the fiscal year (a start date after it counts in Q4; one before it, or none, is left out and counted in the checks).
  **Joiners** and **Committed Accept** = candidates (one position each) whose start date is in the fiscal year.
* **Quarter** of the start date (Q1 = Sep-Nov ... Q4 = Jun-Aug).
* **10K/15K**: a project Job Profile, a 10K/15K justification or, for candidates, a P10k/P15k candidate pool. **ExTeam**:
  Management Level 5-Associate Director, 6-Senior Manager and 7-Manager. **Entry / Apprentice / Expert**: the Workday Job Type
  (Entry Level, Apprentice, Experienced).
* **Covered** = joiners + committed accepts. **Pending to cover** = ATP - covered. **Pending after open demand** = ATP - covered -
  open demand (negative: the open demand is more than what is missing).
* **ATP, attrition and last year's hires** are NOT in the Recruiting file: they come from the ATP export of the HC Plan (the
  plan of the export, by Org Unit L1-L3, country and quarter): ATP = Organic Joiners of the fiscal year (the hires to recruit; the
  inorganic ones are acquisitions), attrition = voluntary + involuntary, last year's hires = Organic Joiners of the previous
  year. The plan is cut by unit, country and quarter only, so it is not available when a skill or level filter is on.
"""

from __future__ import annotations

from datetime import date
from typing import Any

import numpy as np
import pandas as pd

EXTEAM = ("5-", "6-", "7-")
QS = ("Q1", "Q2", "Q3", "Q4")
KEYS = ("o", "ok", "oe", "j", "jk", "je", "c", "ck", "ce")
TOP_UNITS = 25


def _hidden() -> frozenset[str]:
    from app.cargable import views

    return views.hidden_units()


# ------------------------------------------------------------------------------------------------------- the rows
def _quarter(sd: pd.Series, start: pd.Timestamp, end: pd.Timestamp, spill: bool) -> pd.Series:
    """Fiscal quarter of a start date; a date after the year is Q4 when ``spill``; outside / missing → NaN."""
    m = sd.dt.month
    q = ((m - 9) % 12) // 3 + 1
    ok = sd.notna() & (sd >= start)
    ok &= (sd < end) | spill
    q = q.where(sd < end, 4)
    return q.where(ok).astype("Float64")


def _fy_bounds(as_of: date) -> tuple[pd.Timestamp, pd.Timestamp]:
    y = as_of.year if as_of.month >= 9 else as_of.year - 1
    return pd.Timestamp(y, 9, 1), pd.Timestamp(y + 1, 9, 1)


def _long(f: pd.DataFrame, as_of: date) -> tuple[pd.DataFrame, dict[str, int]]:
    """One row per open requisition / joiner / committed accept in the perimeter, with its type, quarter and flags."""
    n = len(f)
    for c, d in (("l4", pd.NA), ("jtype", pd.NA), ("k", False)):
        if c not in f.columns:
            f = f.assign(**{c: d})
    start, end = _fy_bounds(as_of)
    st = f["status"].astype("string")
    d = f[(f["kind"] == "D") & (st == "Open")].copy()
    d["t"], d["v"] = "o", d["pos"].astype(float)
    d["q"] = _quarter(d["sd"], start, end, True)
    c = f[(f["kind"] == "C") & st.isin(["Joiners", "Committed Accept"])].copy()
    c["t"] = np.where(c["status"].astype("string") == "Joiners", "j", "c")
    c["v"] = 1.0
    c["q"] = _quarter(c["sd"], start, end, False)
    checks = {
        "rows": n,
        "open_no_date": int((d["sd"].isna() & (d["pos"] > 0)).sum()),
        "open_before_year": int(((d["sd"] < start) & (d["pos"] > 0)).sum()),
        "hired_outside_year": int((c["q"].isna()).sum()),
    }
    both = pd.concat([d, c])
    both = both[both["q"].notna() & (both["v"] > 0)].copy()
    both["q"] = "Q" + both["q"].astype(int).astype(str)
    both["e"] = both["level"].astype("string").fillna("").str.startswith(EXTEAM)
    both["g"] = both["jtype"].astype("string").map({"Entry Level": "E", "Apprentice": "A"}).fillna("X")
    both["k"] = both["k"].astype(bool)
    both = both.assign(
        l1=both["l1"].astype("string"),
        l2=both["l2"].astype("string"),
        l3=both["l3"].astype("string"),
        l4=both["l4"].astype("string").fillna("—"),
        skill=both["skill"].astype("string").fillna("—"),
        country=both["country"].astype("string"),
    )
    both = both[both["l3"].notna()]
    return both[["t", "v", "q", "l1", "l2", "l3", "l4", "skill", "country", "level", "k", "e", "g"]], checks


def _agg(r: pd.DataFrame) -> dict[str, float]:
    o = dict.fromkeys(KEYS, 0.0)
    if r.empty:
        return o
    for t, g in r.groupby("t"):
        o[t] = float(g["v"].sum())
        o[t + "k"] = float(g.loc[g["k"], "v"].sum())
        o[t + "e"] = float(g.loc[g["e"], "v"].sum())
    return o


def _entry(r: pd.DataFrame) -> dict[str, dict[str, float]]:
    out: dict[str, dict[str, float]] = {"o": {"E": 0.0, "A": 0.0, "X": 0.0}, "j": {"E": 0.0, "A": 0.0, "X": 0.0}}
    for (t, g), x in r[r["t"].isin(["o", "j"])].groupby(["t", "g"]):
        out[t][g] = float(x["v"].sum())
    return out


def _covered(a: dict[str, float]) -> float:
    return a["j"] + a["c"]


# -------------------------------------------------------------------------------------------------------- the view
def _top(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(rows, key=lambda r: -((r["atp"] or 0) or (r["o"] + r["j"] + r["c"])))[:TOP_UNITS]


def view(
    f: pd.DataFrame,
    as_of: date,
    month_label_: str,
    plan: pd.DataFrame | None = None,
    country: str | None = None,
    l3: str | None = None,
    skill: str | None = None,
    level: str | None = None,
    l1: str | None = None,
    l2: str | None = None,
) -> dict[str, Any]:
    """``plan``: the HC Plan quarterly table (l1, l2, l3, country, q, atp, at, h26), or None when the ATP export is not available."""
    hidden = _hidden()
    if l3 and l3 in hidden:
        raise LookupError(f"«{l3}» is not shown")
    rows, checks = _long(f, as_of)
    names = set(rows["l3"].unique())
    allowed = f[["l1", "l2", "l3"]].astype("string").dropna().drop_duplicates()
    if l3 and l3 not in names:
        raise LookupError(f"«{l3}» has no open demand, joiners or committed accepts in FY27")
    if l1:
        rows = rows[rows["l1"] == l1]
    if l2:
        rows = rows[rows["l2"] == l2]
    if country:
        rows = rows[rows["country"] == country]
    if skill:
        rows = rows[rows["skill"] == skill]
    if level:
        rows = rows[rows["level"].astype("string") == level]
    if l3:
        rows = rows[rows["l3"] == l3]
    atp_on = plan is not None and not skill and not level  # the plan has no skill or Management Level (only a level group)
    pl = plan if atp_on and plan is not None else None
    if pl is not None:
        for col, v in (("l1", l1), ("l2", l2), ("l3", l3), ("country", country)):
            if v:
                pl = pl[pl[col] == v]
        pl = pl.merge(allowed, on=["l1", "l2", "l3"])  # the units of the Recruiting file, under the same parents

    def plan_of(col: str, mask: pd.Series | None = None, q: str | None = None) -> float | None:
        if pl is None:
            return None
        g = pl if mask is None else pl[mask]
        if q:
            g = g[g["q"] == q]
        return float(g[col].sum()) if len(g) else None

    # ---- the units: those with demand, joiners or committed accepts, or with a plan
    keys = rows[["l1", "l2", "l3"]].drop_duplicates()
    if pl is not None:
        keys = pd.concat([keys, pl[["l1", "l2", "l3"]].drop_duplicates()]).drop_duplicates()
    keys = keys[keys["l3"].notna()]
    dup = keys["l3"].duplicated(keep=False)
    unit_rows = []
    for (k1, k2, k3), is_dup in zip(keys.itertuples(index=False, name=None), dup, strict=True):
        sub = rows[(rows["l1"] == k1) & (rows["l2"] == k2) & (rows["l3"] == k3)]
        m = None if pl is None else (pl["l1"] == k1) & (pl["l2"] == k2) & (pl["l3"] == k3)
        a = _agg(sub)
        label = f"{k3} · {k2}" if is_dup and not l2 else str(k3)
        row = {"unit": label, "hidden": k3 in hidden, "atp": plan_of("atp", m), "at": plan_of("at", m), **a, "entry": _entry(sub), "_k": (k1, k2, k3)}
        if row["atp"] is not None or any(a.values()):
            unit_rows.append(row)
    listed = [r for r in unit_rows if not r["hidden"]]
    shown = _top(listed)
    tot = _agg(rows)
    t_atp, t_at = plan_of("atp"), plan_of("at")
    by_unit = {
        "rows": [{k: v for k, v in r.items() if k != "_k"} for r in shown],
        "total": {"unit": "Total", "atp": t_atp, "at": t_at, **tot, "entry": _entry(rows)},
        "hidden_inside": any(r["hidden"] for r in unit_rows),
        "count": len(listed),
        "shown": len(shown),
    }

    # ---- by quarter
    q_rows = []
    for q in QS:
        sub = rows[rows["q"] == q]
        q_rows.append({"q": q, "atp": plan_of("atp", None, q), "at": plan_of("at", None, q), "h26": plan_of("h26", None, q), **_agg(sub), "entry": _entry(sub)})
    by_quarter = {"rows": q_rows, "total": {"q": "FY27", "atp": t_atp, "at": t_at, "h26": plan_of("h26"), **tot}}

    # ---- coverage (covered / ATP by unit and quarter)
    cov = []
    for r in shown:
        k1, k2, k3 = r["_k"]
        unit_mask = (rows["l1"] == k1) & (rows["l2"] == k2) & (rows["l3"] == k3)
        m = None if pl is None else (pl["l1"] == k1) & (pl["l2"] == k2) & (pl["l3"] == k3)
        cells = []
        for q in QS:
            a = _agg(rows[unit_mask & (rows["q"] == q)])
            cells.append({"q": q, "atp": plan_of("atp", m, q), "covered": _covered(a), "open": a["o"]})
        cov.append({"unit": r["unit"], "cells": cells, "atp": r["atp"], "covered": _covered(r), "open": r["o"]})

    # ---- the detail of one unit
    detail = None
    if l3:

        def table(col: str) -> list[dict[str, Any]]:
            out = []
            for name, g in rows.groupby(col):
                out.append({"label": str(name), **_agg(g), "entry": _entry(g)})
            return sorted(out, key=lambda r: -(r["o"] + r["j"] + r["c"]))

        detail = {"unit": l3, "by_l4": table("l4"), "by_skill": table("skill")}

    return {
        "month_label": month_label_,
        "as_of": as_of.isoformat(),
        "filters": {"country": country, "l1": l1, "l2": l2, "l3": l3, "skill": skill, "level": level},
        "plan_available": plan is not None,
        "atp_on": atp_on,
        "kpi": {"atp": t_atp, "at": t_at, **tot, "covered": _covered(tot)},
        "by_unit": by_unit,
        "by_quarter": by_quarter,
        "coverage": cov,
        "detail": detail,
        "checks": checks,
    }
