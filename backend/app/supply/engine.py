"""Supply & Demand engine: staffability (people) and open demand (roles) of SPP Iberia, month by month.

Deterministic, no LLM. Definitions (the same ones the Ask answers with):

* **Supply** (Availability file, one row per person; the scope is Org Unit L2 = SPP, or the chosen Org Unit L3):
  HC = people; *Now staffable* / *Coming staffable* = the file's Staffable Detailed Status; *Total staffable* = now + coming;
  *LTA* = people whose AE Status is «Long Term Available». Percentages are over HC.
* **Demand** (Demand file, one row per role; the scope is roles of projects supervised by SPP; the unit is the role's
  Fulfillment L3): *Open demand* = roles whose status starts with «Open» (New, In Process, Need Project Feedback, Confirming
  Candidate); *On-Hold* is counted apart; *Sold* / *Not sold* split the open roles by the sold flag; *Overdue* = open roles flagged
  overdue (target ≤ 8 % of open, alert ≥ 15 %, the dashboard's thresholds). Filled and cancelled roles are not open demand
  but are listed in «Role status» so the total of the file reconciles.
* Units in ``hidden_units.yaml`` are not listed, but their people and roles are inside the totals.
* Months before the first monthly file come from ``config/supply_demand/history_demand.json`` (read off the old dashboard's
  charts: approximate) and are flagged as such; from the first file on, every figure is calculated.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd

from app.paths import CONFIG_DIR
from app.supply.source import SourceFile, month_label

LEVELS = ("Accenture Leadership", "Senior Manager", "Manager", "Consultant", "Analyst", "Associate")  # most senior first
OVERDUE_TARGET = 0.08
OVERDUE_ALERT = 0.15
DIRECT = "(direct)"
HISTORY_PATH = CONFIG_DIR / "supply_demand" / "history_demand.json"


def _hidden() -> frozenset[str]:
    from app.cargable import views

    return views.hidden_units()


def _i(x: Any) -> int:
    return int(x)


def _ratio(a: float, b: float) -> float | None:
    return a / b if b else None


def _level_key(name: str) -> tuple[int, str]:
    return (LEVELS.index(name) if name in LEVELS else len(LEVELS), name)


def _open(f: pd.DataFrame) -> pd.Series:
    return f["status"].astype("string").str.startswith("Open").fillna(False).astype(bool)


# ---------------------------------------------------------------------------------------------------------- supply rows
def supply_row(label: str, f: pd.DataFrame) -> dict[str, Any]:
    hc = len(f)
    st = f["status"].astype("string")
    now = _i(st.eq("Now Staffable").sum())
    coming = _i(st.eq("Coming Staffable").sum())
    lta = _i(f["lta"].sum())
    total = now + coming
    return {"label": label, "hc": hc, "now": now, "coming": coming, "total": total, "pct": _ratio(total, hc), "lta": lta, "lta_pct": _ratio(lta, hc)}


def demand_row(label: str, f: pd.DataFrame) -> dict[str, Any]:
    op = f[_open(f)]
    sold = _i(op["sold"].sum())
    n = len(op)
    overdue = _i(op["overdue"].sum())
    hold = _i(f["status"].astype("string").eq("On-Hold").sum())
    return {
        "label": label,
        "open": n,
        "sold": sold,
        "not_sold": n - sold,
        "sold_pct": _ratio(sold, n),
        "overdue": overdue,
        "overdue_pct": _ratio(overdue, n),
        "on_hold": hold,
    }


def _overdue_state(pct: float | None) -> str:
    if pct is None:
        return "ok"
    return "alert" if pct >= OVERDUE_ALERT else "watch" if pct > OVERDUE_TARGET else "ok"


class SupplyDemand:
    def __init__(self, frames: dict[str, dict[str, pd.DataFrame]], files: list[SourceFile] | None = None, history: dict | None = None):
        self.supply = dict(sorted(frames.get("supply", {}).items()))
        self.demand = dict(sorted(frames.get("demand", {}).items()))
        self.files = files or []
        if history is None:
            try:
                history = json.loads(Path(HISTORY_PATH).read_text(encoding="utf8"))
            except (OSError, ValueError):
                history = {"scopes": {}, "note": ""}
        self.history = history

    # ------------------------------------------------------------------------------------------------------ months
    def months(self) -> list[str]:
        return sorted(set(self.supply) | set(self.demand))

    @staticmethod
    def _pick(frames: dict[str, pd.DataFrame], month: str | None) -> tuple[str, pd.DataFrame] | None:
        if not frames:
            return None
        ms = sorted(frames)
        ok = [m for m in ms if month is None or m <= month]
        if not ok:
            return None
        return ok[-1], frames[ok[-1]]

    def _as_of(self, frames: dict[str, pd.DataFrame], month: str) -> date:
        return frames[month]["snap"].max().date()

    def meta_view(self) -> dict[str, Any]:
        ms = self.months()
        return {
            "months": [{"key": m, "label": month_label(m)} for m in ms],
            "latest": ms[-1] if ms else None,
            "supply_months": sorted(self.supply),
            "demand_months": sorted(self.demand),
            "files": [{"kind": f.kind, "name": f.path.name, "month": f.month, "as_of": f.as_of.isoformat(), "rows": f.rows} for f in self.files],
            "history_note": self.history.get("note", ""),
            "overdue_target": OVERDUE_TARGET,
            "overdue_alert": OVERDUE_ALERT,
        }

    # ---------------------------------------------------------------------------------------------------- options
    def options(self, month: str | None = None) -> dict[str, Any]:
        hidden = _hidden()
        units: list[tuple[str, int]] = []
        got = self._pick(self.supply, month)
        countries: set[str] = set()
        levels: set[str] = set()
        if got:
            f = got[1]
            spp = f[f["l2"] == "SPP"]
            vc = spp["l3"].astype("string").value_counts()
            units = [(str(n), _i(c)) for n, c in vc.items() if n not in hidden and pd.notna(n)]
            if (f["l3"] == "ATC Global Network").any():
                units.append(("ATC Global Network", _i((f["l3"] == "ATC Global Network").sum())))
            countries |= {str(c) for c in f["country"].dropna().unique()}
            levels |= {str(c) for c in f["level"].dropna().unique()}
        gd = self._pick(self.demand, month)
        if gd:
            countries |= {str(c) for c in gd[1]["country"].dropna().unique()}
            levels |= {str(c) for c in gd[1]["level"].dropna().unique()}
            known = {u for u, _ in units}
            for n in gd[1]["l3"].astype("string").dropna().unique():
                if n not in hidden and n not in known and (_open(gd[1][gd[1]["l3"] == n])).sum() > 0:
                    units.append((str(n), 0))
        units.sort(key=lambda t: -t[1])
        return {
            "units": [u for u, _ in units],
            "countries": sorted(c for c in countries if c in ("Spain", "Portugal", "Andorra")),
            "levels": sorted((x for x in levels if x in LEVELS), key=_level_key),
        }

    # ---------------------------------------------------------------------------------------------------- supply
    @staticmethod
    def _sup_scope(f: pd.DataFrame, country: str | None, l3: str | None, level: str | None) -> pd.DataFrame:
        f = f[f["l3"] == l3] if l3 else f[f["l2"] == "SPP"]
        if country:
            f = f[f["country"] == country]
        if level:
            f = f[f["level"] == level]
        return f

    @staticmethod
    def _label(country: str | None, l3: str | None, level: str | None) -> str:
        parts = [l3 or "SPP Iberia"]
        if country:
            parts.append(country)
        if level:
            parts.append(level)
        return " · ".join(parts)

    def _by_level(self, f: pd.DataFrame, row) -> list[dict[str, Any]]:
        names = sorted({str(x) for x in f["level"].dropna().unique()}, key=_level_key)
        return [row(n, f[f["level"] == n]) for n in names]

    def supply_view(self, month: str | None, country: str | None = None, l3: str | None = None, level: str | None = None) -> dict[str, Any]:
        got = self._pick(self.supply, month)
        if not got:
            raise LookupError("No Availability file for that month or before")
        m, full = got
        hidden = _hidden()
        f = self._sup_scope(full, country, l3, level)
        no_level = self._sup_scope(full, country, l3, None)
        no_country = self._sup_scope(full, None, l3, level)

        key = "l4" if l3 else "l3"
        g = f[key].astype("string").fillna(DIRECT)
        rows = []
        for name in g.value_counts().index:
            if name in hidden:
                continue
            sub = f[g == name]
            r = supply_row(str(name), sub)
            r["children"] = self._by_level(sub, supply_row)
            rows.append(r)
        trend = []
        for tm, tf in self.supply.items():
            tr = supply_row(tm, self._sup_scope(tf, country, l3, level))
            tr.update(month=tm, label=month_label(tm), as_of=self._as_of(self.supply, tm).isoformat())
            trend.append(tr)
        return {
            "month": m,
            "month_label": month_label(m),
            "as_of": self._as_of(self.supply, m).isoformat(),
            "requested": month,
            "label": self._label(country, l3, level),
            "filters": {"country": country, "l3": l3, "level": level},
            "kpi": supply_row("Total", f),
            "by_level": self._by_level(no_level, supply_row),
            "unit_title": "Org Unit L4" if l3 else "Org Unit L3",
            "by_unit": rows,
            "by_country": [supply_row(c, no_country[no_country["country"] == c]) for c in ("Spain", "Portugal", "Andorra") if (no_country["country"] == c).any()],
            "trend": trend,
        }

    # --------------------------------------------------------------------------------------------------- demand
    @staticmethod
    def _dem_scope(f: pd.DataFrame, country: str | None, l3: str | None, level: str | None) -> pd.DataFrame:
        if l3:
            f = f[f["l3"] == l3]
        if country:
            f = f[f["country"] == country]
        if level:
            f = f[f["level"] == level]
        return f

    def _history(self, country: str | None, l3: str | None, level: str | None) -> dict[str, Any] | None:
        if level or (country and l3):
            return None
        key = f"country:{country}" if country else f"l3:{l3}" if l3 else "SPP"
        return self.history.get("scopes", {}).get(key)

    def demand_view(self, month: str | None, country: str | None = None, l3: str | None = None, level: str | None = None) -> dict[str, Any]:
        got = self._pick(self.demand, month)
        if not got:
            raise LookupError("No Demand file for that month or before")
        m, full = got
        hidden = _hidden()
        f = self._dem_scope(full, country, l3, level)
        no_level = self._dem_scope(full, country, l3, None)
        no_country = self._dem_scope(full, None, l3, level)
        kpi = demand_row("Total", f)
        kpi["overdue_state"] = _overdue_state(kpi["overdue_pct"])

        units = []
        gl3 = f["l3"].astype("string").fillna("(no unit)")
        for name in gl3.value_counts().index:
            if name in hidden:
                continue
            sub = f[gl3 == name]
            r = demand_row(str(name), sub)
            if r["open"] == 0 and r["on_hold"] == 0:
                continue
            r["children"] = [x for x in self._by_level(sub, demand_row) if x["open"] or x["on_hold"]]
            units.append(r)
        units.sort(key=lambda r: -r["open"])

        op = f[_open(f)]
        cl = op["client"].astype("string").fillna("(no client)")
        clients = []
        for name in cl.value_counts().index[:15]:
            clients.append(demand_row(str(name), op[cl == name]))

        st = f["status"].astype("string")
        statuses = [{"label": str(s), "roles": _i(n)} for s, n in st.value_counts().items()]
        order = ["Open - New", "Open - In Process", "Open - Need Project Feedback", "Open - Confirming Candidate", "On-Hold", "Filled - Pending Joiner", "Filled", "Cancelled"]
        statuses.sort(key=lambda r: (order.index(r["label"]) if r["label"] in order else len(order), r["label"]))

        points: list[dict[str, Any]] = []
        for tm, tf in self.demand.items():
            r = demand_row(tm, self._dem_scope(tf, country, l3, level))
            points.append({"month": tm, "label": month_label(tm), "sold": r["sold"], "not_sold": r["not_sold"], "source": "files"})
        hist = self._history(country, l3, level)
        if hist and points:
            first = points[0]["month"]
            old = [
                {"month": hm, "label": month_label(hm), "sold": hs, "not_sold": hn, "source": "history"}
                for hm, hs, hn in zip(hist["months"], hist["sold"], hist["not_sold"], strict=False)
                if hm < first
            ]
            points = old + points
        return {
            "month": m,
            "month_label": month_label(m),
            "as_of": self._as_of(self.demand, m).isoformat(),
            "requested": month,
            "label": self._label(country, l3, level).replace("SPP Iberia", "SPP Iberia"),
            "filters": {"country": country, "l3": l3, "level": level},
            "kpi": kpi | {"roles": len(f)},
            "by_unit": units,
            "by_level": [x for x in self._by_level(no_level, demand_row) if x["open"] or x["on_hold"]],
            "by_country": [demand_row(c, no_country[no_country["country"] == c]) for c in ("Spain", "Portugal", "Andorra") if (no_country["country"] == c).any()],
            "clients": clients,
            "statuses": statuses,
            "trend": points,
            "trend_note": self.history.get("note", "") if any(p["source"] == "history" for p in points) else "",
        }
