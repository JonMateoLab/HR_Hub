"""Talent Acquisition engine: managed demand (positions) and the candidate pipeline, month by month. Deterministic, no LLM.

The definitions are those of the Recruiting sheet of the SPP Iberia dashboard (its JavaScript), applied to the monthly file:

* A **requisition** (row of ``Demanda``) carries a number of **positions**. *Open*, *Frozen* and *Canceled* (status «Closed»)
  positions are the sums of that number by requisition status.
* **Filled** positions = candidates in status *Committed Accept* or *Joiners* (one candidate, one position).
* **Overdue** = open (or frozen) positions whose target start date has passed the report date.
* *% Canceled* = canceled / (open + frozen + canceled + filled); *% Filled* = filled / (open + filled).
* **Demand filled by month** = joiners and committed accepts by the month of their start date, from the start of the fiscal year
  (before it: one «≤» bucket); a committed accept whose start date has already passed is counted in the month after the
  report date. **Ageing** = days since the requisition status date, in requisitions; **overdue ageing** = days since the target
  start date, in positions.
* **Pipeline**: *in process* = Screen, Assessment, Interview, Pending to be Offered, Extended Offer, Compliance Check; *offers
  extended* = joiners + committed accepts + rejected offers; the % of a stage is over the candidates (or over the offers).
* Org Units in ``hidden_units.yaml`` are not listed, but their positions and candidates are inside every total.
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any

import pandas as pd

from app.talent import partners
from app.talent.source import TalentFile, month_label

IN_PROC = ("Screen", "Assessment", "Interview", "Pending to be Offered", "Extended Offer (Pending Acceptance)", "Compliance Check")
HIRE = ("Joiners", "Committed Accept")
STAGES = (
    ("Screen", "Screen"),
    ("Assessment", "Assessment"),
    ("Interview", "Interview"),
    ("Compliance Check", "Compliance Check"),
    ("Pending to be Offered", "Pending to be Offered"),
    ("Extended Offer (Pending Acceptance)", "Offer Extended"),
)
ECON = ("Accepted Offer Elsewhere - Package", "Compensation or benefits Insufficient", "Accepted Counter-Offer", "Accepted another Accenture Offer")
AGE_BUCKETS = (("< 30 d", 0, 29), ("30 – 60 d", 30, 59), ("60 – 90 d", 60, 89), ("90 – 180 d", 90, 179), ("> 180 d", 180, 10**6))
OVERDUE_BUCKETS = (("0 d", 0, 0), ("1 – 7 d", 1, 7), ("8 – 14 d", 8, 14), ("15 – 30 d", 15, 30), ("> 30 d", 31, 10**6))
TOP = 10
NONE = "—"
DIMS = {"l3": "Org Unit L3", "skill": "Skill", "level": "Management level", "city": "City"}


def _hidden() -> frozenset[str]:
    from app.cargable import views

    return views.hidden_units()


def _ratio(a: float, b: float) -> float | None:
    return a / b if b else None


def _level_no(name: str) -> int:
    m = re.match(r"^(\d+)", name)
    return int(m.group(1)) if m else 99


def _s(f: pd.DataFrame, col: str) -> pd.Series:
    return f[col].astype("string")


def _fy_start(d: date) -> date:
    """First of September of the fiscal year the date is in."""
    return date(d.year if d.month >= 9 else d.year - 1, 9, 1)


def _next_month(d: date) -> str:
    n = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
    return f"{n.year}-{n.month:02d}"


def _months(a: str, b: str) -> list[str]:
    y, m = (int(x) for x in a.split("-"))
    y2, m2 = (int(x) for x in b.split("-"))
    out = []
    while (y, m) <= (y2, m2):
        out.append(f"{y}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def _short(month: str) -> str:
    y, m = month.split("-")
    return f"{('Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec')[int(m) - 1]}-{y[2:]}"


class Talent:
    def __init__(self, frames: dict[str, pd.DataFrame], dates: dict[str, date], files: list[TalentFile] | None = None):
        self.frames = dict(sorted(frames.items()))
        self.dates = dates
        self.files = files or []

    # ------------------------------------------------------------------------------------------------------ months
    def months(self) -> list[str]:
        return sorted(self.frames)

    def _pick(self, month: str | None) -> str:
        ok = [m for m in self.months() if month is None or m <= month]
        if not ok:
            raise LookupError("No Recruiting file for that month or before")
        return ok[-1]

    def meta_view(self) -> dict[str, Any]:
        ms = self.months()
        return {
            "months": [{"key": m, "label": month_label(m)} for m in ms],
            "latest": ms[-1] if ms else None,
            "files": [{"name": f.path.name, "month": f.month, "as_of": f.as_of.isoformat(), "rows": f.rows} for f in self.files],
        }

    def options(self, month: str | None = None, l1: str | None = None, l2: str | None = None) -> dict[str, Any]:
        """What each filter offers; Org Unit L2 follows the chosen L1 and the L3 units follow L1 and L2."""
        f = self.frames[self._pick(month)]
        hidden = _hidden()
        d = f[f["kind"] == "D"]

        def names(frame: pd.DataFrame, col: str) -> list[str]:
            return [str(u) for u in _s(frame, col).value_counts().index if pd.notna(u)]

        d1 = d[d["l1"] == l1] if l1 else d
        d2 = d1[d1["l2"] == l2] if l2 else d1
        skills = names(d2, "skill")[:40]
        levels = sorted((str(x) for x in f["level"].dropna().unique()), key=lambda x: (_level_no(x), x))
        return {
            "l1": [u for u in names(d, "l1") if u not in hidden],
            "l2": [u for u in names(d1, "l2") if u not in hidden],
            "units": [u for u in names(d2, "l3") if u not in hidden],
            "countries": sorted(str(c) for c in f["country"].dropna().unique()),
            "skills": skills,
            "levels": levels,
        }

    # ----------------------------------------------------------------------------------------------------- scope
    @staticmethod
    def _scope(f: pd.DataFrame, country: str | None, l3: str | None, skill: str | None, level: str | None = None, l1: str | None = None, l2: str | None = None) -> pd.DataFrame:
        if l1:
            f = f[f["l1"] == l1]
        if l2:
            f = f[f["l2"] == l2]
        if country:
            f = f[f["country"] == country]
        if l3:
            f = f[f["l3"] == l3]
        if skill:
            f = f[f["skill"] == skill]
        if level:
            f = f[f["level"] == level]
        return f

    @staticmethod
    def _label(country: str | None, l3: str | None, skill: str | None, level: str | None = None, l1: str | None = None, l2: str | None = None) -> str:
        head = l3 or l2 or l1 or "SPP Iberia"
        return " · ".join([head, *(x for x in (country, skill, re.sub(r"^\d+-", "", level) if level else None) if x)])

    # ------------------------------------------------------------------------------------------------- pieces
    @staticmethod
    def _od(a: pd.DataFrame, today: pd.Timestamp) -> int:
        return int(a.loc[a["sd"].notna() & (a["sd"] <= today), "pos"].sum())

    def _kpis(self, f: pd.DataFrame, today: pd.Timestamp) -> dict[str, Any]:
        D = f[f["kind"] == "D"]
        C = f[f["kind"] == "C"]
        sd, sc = _s(D, "status"), _s(C, "status")
        op, fr, cl = D[sd == "Open"], D[sd == "Frozen"], D[sd == "Closed"]
        open_pos, frozen_pos, canceled = int(op["pos"].sum()), int(fr["pos"].sum()), int(cl["pos"].sum())
        ca, jo = int((sc == "Committed Accept").sum()), int((sc == "Joiners").sum())
        filled = ca + jo
        return {
            "open": open_pos,
            "open_reqs": len(op),
            "open_overdue": self._od(op, today),
            "open_overdue_pct": _ratio(self._od(op, today), open_pos),
            "frozen": frozen_pos,
            "frozen_overdue": self._od(fr, today),
            "frozen_overdue_pct": _ratio(self._od(fr, today), frozen_pos),
            "canceled": canceled,
            "canceled_pct": _ratio(canceled, open_pos + frozen_pos + canceled + filled),
            "filled": filled,
            "filled_pct": _ratio(filled, open_pos + filled),
            "committed": ca,
            "joiners": jo,
            "total_positions": open_pos + frozen_pos + canceled + filled,
        }

    def _filled_by_month(self, C: pd.DataFrame, today: pd.Timestamp, as_of: date) -> list[dict[str, Any]]:
        w0 = _fy_start(as_of)
        w0k = f"{w0.year}-{w0.month:02d}"
        prev = w0 - timedelta(days=1)
        sc = _s(C, "status")
        fj, fc = C[(sc == "Joiners") & C["sd"].notna()], C[(sc == "Committed Accept") & C["sd"].notna()]

        def key(sd: pd.Series, late_to: str | None) -> pd.Series:
            k = sd.dt.strftime("%Y-%m")
            if late_to:
                k = k.where(sd > today, late_to)  # a committed accept whose start date has passed lands next month
            return k.where(k >= w0k, "PRE")

        kj, kc = key(fj["sd"], None), key(fc["sd"], _next_month(as_of))
        buckets = sorted({k for k in [*kj, *kc] if k != "PRE"})
        if not buckets:
            return []
        cats = (["PRE"] if (kj == "PRE").any() else []) + _months(w0k, max(buckets[-1], w0k))
        out = []
        for k in cats:
            j, c = int((kj == k).sum()), int((kc == k).sum())
            out.append({"key": k, "label": ("≤ " + _short(f"{prev.year}-{prev.month:02d}")) if k == "PRE" else _short(k), "joiners": j, "committed": c, "total": j + c})
        tot = sum(p["total"] for p in out)
        for p in out:
            p["pct"] = _ratio(p["total"], tot)
        return out

    @staticmethod
    def _monthly(open_reqs: pd.DataFrame, filled: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Month by month: positions **closed** (filled: joiners and committed accepts by the month they start) and positions
        **due** (positions of the open requisitions by the month they have to be closed, i.e. their target start date; a
        position already due before the fiscal year counts in its first month). From the fiscal year start to the last month
        that has either."""
        closed = {p["key"]: p["total"] for p in filled if p["key"] != "PRE"}
        if not closed:
            return []
        first = min(closed)
        d = open_reqs[open_reqs["sd"].notna()]
        due: dict[str, int] = {}
        for k, n in d.groupby(d["sd"].dt.strftime("%Y-%m"))["pos"].sum().items():
            key = max(str(k), first)
            due[key] = due.get(key, 0) + int(n)
        keys = [*closed, *due]
        out = [{"key": k, "label": _short(k), "closed": int(closed.get(k, 0)), "due": int(due.get(k, 0))} for k in _months(first, max(keys))]
        last = max((i for i, p in enumerate(out) if p["closed"] or p["due"]), default=0)
        return out[: last + 1]

    @staticmethod
    def _ageing(open_reqs: pd.DataFrame, today: pd.Timestamp) -> list[dict[str, Any]]:
        d = open_reqs[open_reqs["rd"].notna()]
        days = (today - d["rd"]).dt.days.clip(lower=0)
        rows = [{"label": lab, "n": int(((days >= a) & (days <= b)).sum())} for lab, a, b in AGE_BUCKETS]
        tot = sum(r["n"] for r in rows)
        for r in rows:
            r["pct"] = _ratio(r["n"], tot)
            r["old"] = r["label"] in ("90 – 180 d", "> 180 d")
        return rows

    @staticmethod
    def _overdue_ageing(open_reqs: pd.DataFrame, today: pd.Timestamp) -> list[dict[str, Any]]:
        d = open_reqs[open_reqs["sd"].notna() & (open_reqs["sd"] <= today)]
        days = (today - d["sd"]).dt.days
        rows = [{"label": lab, "n": int(d.loc[(days >= a) & (days <= b), "pos"].sum())} for lab, a, b in OVERDUE_BUCKETS]
        tot = sum(r["n"] for r in rows)
        for r in rows:
            r["pct"] = _ratio(r["n"], tot)
        return rows

    @staticmethod
    def _pos_table(f: pd.DataFrame, col: str, hidden: frozenset[str]) -> dict[str, Any]:
        D, C = f[f["kind"] == "D"], f[(f["kind"] == "C") & _s(f, "status").isin(HIRE)]
        key_d, key_c = _s(D, col).fillna(NONE), _s(C, col).fillna(NONE)
        sd = _s(D, "status")
        rows = []
        for k in sorted(set(key_d) | set(key_c)):
            d, c = D[key_d == k], C[key_c == k]
            op, fr, ca = int(d.loc[sd[d.index] == "Open", "pos"].sum()), int(d.loc[sd[d.index] == "Frozen", "pos"].sum()), int(d.loc[sd[d.index] == "Closed", "pos"].sum())
            rows.append({"label": str(k), "open": op, "frozen": fr, "canceled": ca, "filled": len(c)})
        total = {"label": "TOTAL", **{m: sum(r[m] for r in rows) for m in ("open", "frozen", "canceled", "filled")}}

        def finish(r: dict[str, Any]) -> dict[str, Any]:
            r["total"] = r["open"] + r["frozen"] + r["canceled"] + r["filled"]
            r["filled_pct"] = _ratio(r["filled"], r["open"] + r["filled"])
            return r

        shown = [r for r in rows if not (col == "l3" and r["label"] in hidden)]
        if col == "level":
            shown.sort(key=lambda r: (_level_no(r["label"]), r["label"]))
            remaining = None
        else:
            shown.sort(key=lambda r: (-r["open"], -r["filled"], r["label"]))
            remaining = None
            if len(shown) > TOP + 1:
                rest = shown[TOP:]
                shown = shown[:TOP]
                remaining = {"label": f"Remaining ({len(rest)})", **{m: sum(r[m] for r in rest) for m in ("open", "frozen", "canceled", "filled")}}
        return {
            "title": DIMS[col],
            "rows": [finish(r) for r in shown],
            "remaining": finish(remaining) if remaining else None,
            "total": finish(total),
            "hidden_inside": col == "l3" and any(r["label"] in hidden for r in rows),
        }

    @staticmethod
    def _cand_table(C: pd.DataFrame, col: str, hidden: frozenset[str]) -> dict[str, Any]:
        sc, key = _s(C, "status"), _s(C, col).fillna(NONE)
        cols = {"in_process": sc.isin(IN_PROC), "rejected": sc == "Rejected", "declined": sc == "Declined", "offer_rejected": sc == "Rejected Offer", "committed": sc == "Committed Accept", "joiners": sc == "Joiners"}
        rows = []
        for k in sorted(set(key)):
            m = key == k
            r = {"label": str(k), "total": int(m.sum()), **{n: int((m & v).sum()) for n, v in cols.items()}}
            rows.append(r)
        total = {"label": "TOTAL", "total": len(C), **{n: int(v.sum()) for n, v in cols.items()}}
        shown = [r for r in rows if not (col == "l3" and r["label"] in hidden)]
        remaining = None
        if col == "level":
            shown.sort(key=lambda r: (_level_no(r["label"]), r["label"]))
        else:
            shown.sort(key=lambda r: (-r["total"], r["label"]))
            if len(shown) > TOP + 1:
                rest = shown[TOP:]
                shown = shown[:TOP]
                remaining = {"label": f"Remaining ({len(rest)})", **{n: sum(r[n] for r in rest) for n in ("total", *cols)}}
        return {"title": DIMS[col], "rows": shown, "remaining": remaining, "total": total, "hidden_inside": col == "l3" and any(r["label"] in hidden for r in rows)}

    def _pipeline(self, C: pd.DataFrame) -> dict[str, Any]:
        sc = _s(C, "status")
        n = lambda s: int((sc == s).sum())  # noqa: E731
        inproc = int(sc.isin(IN_PROC).sum())
        j, ca, ro, rj, dc = n("Joiners"), n("Committed Accept"), n("Rejected Offer"), n("Rejected"), n("Declined")
        offers = j + ca + ro
        total = len(C)
        stages = [{"label": lab, "n": n(s), "pct": _ratio(n(s), inproc)} for s, lab in STAGES]
        ro_rows = C[sc == "Rejected Offer"]
        rk = _s(ro_rows, "reason").map(lambda r: "Economic reasons" if r in ECON else (r if pd.notna(r) else "No reason recorded"))
        reasons = [{"label": k, "n": int(v), "pct": _ratio(int(v), len(ro_rows))} for k, v in rk.value_counts().items()]
        jn = C[sc == "Joiners"]
        sk = _s(jn, "source").fillna(NONE)
        sources = [{"label": str(k), "n": int(v), "pct": _ratio(int(v), len(jn))} for k, v in sk.value_counts().items()]
        return {
            "kpi": {
                "total": total,
                "in_process": inproc,
                "in_process_pct": _ratio(inproc, total),
                "rejected": rj,
                "rejected_pct": _ratio(rj, total),
                "declined": dc,
                "declined_pct": _ratio(dc, total),
                "offers": offers,
                "offers_pct": _ratio(offers, total),
                "offer_rejected": ro,
                "offer_rejected_pct": _ratio(ro, offers),
                "committed": ca,
                "committed_pct": _ratio(ca, offers),
                "joiners": j,
                "joiners_pct": _ratio(j, offers),
            },
            "stages": stages,
            "reasons": reasons,
            "sources": sources,
        }

    # ------------------------------------------------------------------------------------------------------ view
    def partners_view(
        self, month: str | None = None, plan: pd.DataFrame | None = None, country: str | None = None, l3: str | None = None, skill: str | None = None, level: str | None = None, l1: str | None = None, l2: str | None = None
    ) -> dict[str, Any]:
        """The Partners sheet (open demand, joiners and committed accepts against the ATP of the HC Plan export)."""
        m = self._pick(month)
        return partners.view(self.frames[m], self.dates[m], month_label(m), plan, country, l3, skill, level, l1, l2)

    def recruiting_view(
        self, month: str | None, country: str | None = None, l3: str | None = None, skill: str | None = None, level: str | None = None, l1: str | None = None, l2: str | None = None
    ) -> dict[str, Any]:
        m = self._pick(month)
        as_of = self.dates[m]
        today = pd.Timestamp(as_of)
        hidden = _hidden()
        f = self._scope(self.frames[m], country, l3, skill, level, l1, l2)
        D, C = f[f["kind"] == "D"], f[f["kind"] == "C"]
        op = D[_s(D, "status") == "Open"]
        trend = []
        for tm, tf in self.frames.items():
            t_as = pd.Timestamp(self.dates[tm])
            k = self._kpis(self._scope(tf, country, l3, skill, level, l1, l2), t_as)
            tc = self._scope(tf, country, l3, skill, level, l1, l2)
            tc = tc[tc["kind"] == "C"]
            trend.append({"month": tm, "label": month_label(tm), "open": k["open"], "frozen": k["frozen"], "filled": k["filled"], "joiners": k["joiners"], "in_process": int(_s(tc, "status").isin(IN_PROC).sum())})
        return {
            "month": m,
            "month_label": month_label(m),
            "as_of": as_of.isoformat(),
            "requested": month,
            "label": self._label(country, l3, skill, level, l1, l2),
            "filters": {"l1": l1, "l2": l2, "country": country, "l3": l3, "skill": skill, "level": level},
            "kpi": self._kpis(f, today),
            "filled_by_month": (fbm := self._filled_by_month(C, today, as_of)),
            "monthly": self._monthly(op, fbm),
            "ageing": self._ageing(op, today),
            "overdue_ageing": self._overdue_ageing(op, today),
            "dims": [self._pos_table(f, c, hidden) for c in ("l3", "skill", "level", "city")],
            "pipeline": self._pipeline(C),
            "cand_tables": [self._cand_table(C, c, hidden) for c in ("l3", "level")],
            "trend": trend,
        }
