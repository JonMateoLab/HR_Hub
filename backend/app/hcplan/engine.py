"""The HC Plan engine: headcount, joiners, exits and promotions of the plan year against the year before.

Everything is computed from the ATP export (``source.read_frame``); no figure is typed in. Definitions (they reproduce the
HC Plan dashboard of the TP&O team, figure by figure):

* a **period** is a month; a quarter with no monthly rows (FY27 Q3 and Q4 in the export) is one period of its own;
* **start** = Beginning FTE of the first period, **end** = Ending FTE of the last one;
* **joiners** = organic + inorganic; **exits** = voluntary + involuntary (non-regular exits are not counted);
* **organic growth** = (organic joiners − exits) / start; **rates** divide by the average of start and end;
* the **Total** is the sum of the five segments (MU, ATC Spain, ATC Portugal, GO Spain, GO Portugal), not the whole universe;
* **ACN Construct (Boslan)** is a sixth line shown next to them: it is part of the MU (Org Unit 6 «Infra & Capital Projects BOSLAN» and
  Org Unit 5 «Boslan sales»), so it is NOT added to the Total (it would count twice).

A period is «actual» when every row in it is Actuals; otherwise it is a plan (forecast).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

import pandas as pd

from app.hcplan.source import AtpMeta

FLOWS = ("org_j", "inorg_j", "vol_a", "inv_a", "promos", "promos_out", "mov_in", "mov_out")
_METRIC_OF = {
    "Organic Joiners": "org_j",
    "Inorganic Joiners": "inorg_j",
    "Voluntary Attrition": "vol_a",
    "Involuntary Attrition": "inv_a",
    "Promotions In": "promos",
    "Promotions Out": "promos_out",
    "Movements In": "mov_in",
    "Movements Out": "mov_out",
}
MU_FILTER = {"l1": "EMEA Market", "l2": "SPP"}


@dataclass(frozen=True)
class Segment:
    key: str
    label: str
    where: dict[str, str]  # column -> value, all must match
    country: str | None = None
    any_of: tuple[tuple[str, str], ...] = ()  # besides `where`, at least one of these (column, value) pairs must match
    memo: bool = False  # a line inside another segment: shown, but not added to the Total


SEGMENTS: tuple[Segment, ...] = (
    Segment("MU", "MU (SPP)", MU_FILTER),
    Segment("ATC_ES", "ATC Spain", {"l2": "Technology", "l3": "ATC Global Network"}, "Spain"),
    Segment("ATC_PT", "ATC Portugal", {"l2": "Technology", "l3": "ATC Global Network"}, "Portugal"),
    Segment("GO_ES", "GO Spain", {"l2": "Industry and Process", "l3": "Global Operations"}, "Spain"),
    Segment("GO_PT", "GO Portugal", {"l2": "Industry and Process", "l3": "Global Operations"}, "Portugal"),
    Segment("BOSLAN", "ACN Construct (Boslan)", MU_FILTER, None, (("l6", "Infra & Capital Projects BOSLAN"), ("l5", "Boslan sales")), memo=True),
)
# the segments that make up the Total (a memo line lives inside one of them)
TOTAL_SEGMENTS = tuple(s for s in SEGMENTS if not s.memo)
SEGMENT_BY_KEY = {s.key: s for s in SEGMENTS}
TOTAL_KEY = "Total"
TOTAL_LABEL = "Total"
# Management levels from the most senior down, the order they are shown in when a unit opens; anything else goes last.
LEVEL_ORDER = ("Senior Managing Director", "Managing Director", "Senior Manager", "Manager", "Consultant", "Analyst", "Associate", "NA")
MONTH_ABBR = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def month_label(ts: pd.Timestamp) -> str:
    return f"{MONTH_ABBR[ts.month - 1]} {ts.year}"


def fy_label(fy: int) -> str:
    return f"FY{fy % 100:02d}"


def _rates(o: dict[str, Any]) -> dict[str, Any]:
    """tot_j / tot_a and every ratio, from the raw sums (the one place where they are calculated)."""
    o["tot_j"] = o["org_j"] + o["inorg_j"]
    o["tot_a"] = o["vol_a"] + o["inv_a"]
    beg, end = o["beg"], o["end"]
    avg = (beg + end) / 2

    def div(a: float, b: float) -> float | None:
        return a / b * 100 if b > 0 else None

    o["pct_org"] = div(o["org_j"] - o["tot_a"], beg)
    o["pct_net"] = div(o["tot_j"] - o["tot_a"], beg)  # all joiners (organic + inorganic) minus exits: the «% Org.» of the ATP variations
    o["pct_inorg"] = div(o["inorg_j"], beg)
    o["attr_rate"] = div(o["tot_a"], avg)
    o["vol_rate"] = div(o["vol_a"], avg)
    o["inv_rate"] = div(o["inv_a"], avg)
    o["promo_rate"] = div(o["promos"], beg)
    return o


def _period_from(g: pd.DataFrame, label: str, kind: str, q: int) -> dict[str, Any]:
    by = g.groupby("metric")["value"].sum()
    p: dict[str, Any] = {
        "label": label,
        "kind": kind,  # "month" | "quarter" (a quarter with no monthly rows)
        "q": q,
        "actual": bool((g["dtype"] == "Actuals").all()),
        "beg": float(by.get("Beginning FTE", 0.0)),
        "end": float(by.get("Ending FTE", 0.0)),
    }
    for metric, key in _METRIC_OF.items():
        p[key] = float(by.get(metric, 0.0))
    p["tot_j"] = p["org_j"] + p["inorg_j"]
    p["tot_a"] = p["vol_a"] + p["inv_a"]
    p["net"] = p["end"] - p["beg"]
    return p


def _periods(df: pd.DataFrame) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for q in (1, 2, 3, 4):
        dq = df[df["q"] == q]
        monthly = dq[dq["mon"].notna()]
        if len(monthly):
            for mon, g in monthly.groupby("mon", sort=True):
                out.append(_period_from(g, month_label(mon), "month", q))
        else:
            g = dq[dq["mon"].isna()]
            if len(g):
                out.append(_period_from(g, f"Q{q}", "quarter", q))
    return out


def _sum_periods(parts: list[list[dict[str, Any]]]) -> list[dict[str, Any]]:
    """Add several segments period by period (they share the same periods; a period missing in one counts as zero)."""
    merged: dict[str, dict[str, Any]] = {}
    order: list[str] = []
    for periods in parts:
        for p in periods:
            if p["label"] not in merged:
                merged[p["label"]] = {**p, "actual": p["actual"]}
                order.append(p["label"])
                continue
            m = merged[p["label"]]
            for k in ("beg", "end", *FLOWS):
                m[k] += p[k]
            m["actual"] = m["actual"] and p["actual"]
    for m in merged.values():
        m["tot_j"] = m["org_j"] + m["inorg_j"]
        m["tot_a"] = m["vol_a"] + m["inv_a"]
        m["net"] = m["end"] - m["beg"]
    return [merged[k] for k in order]


def _fy_from(periods: list[dict[str, Any]]) -> dict[str, Any]:
    if not periods:
        return _rates({"beg": 0.0, "end": 0.0, **{k: 0.0 for k in FLOWS}, "periods": 0, "actual_periods": 0})
    o: dict[str, Any] = {"beg": periods[0]["beg"], "end": periods[-1]["end"]}
    for k in FLOWS:
        o[k] = sum(p[k] for p in periods)
    o["periods"] = len(periods)
    o["actual_periods"] = sum(1 for p in periods if p["actual"])
    return _rates(o)


class Plan:
    """A loaded ATP export and every view of it."""

    def __init__(self, frame: pd.DataFrame, meta: AtpMeta):
        self.f = frame
        self.meta = meta
        self.fy = meta.fy
        self.prior = meta.prior_fy
        self._cache: dict[Any, Any] = {}

    # ---- selection --------------------------------------------------------------------------------------------
    def _mask(self, where: dict[str, str], country: str | None = None, extra: dict[str, str] | None = None, any_of: tuple[tuple[str, str], ...] = ()) -> pd.Series:
        m = pd.Series(True, index=self.f.index)
        for col, val in {**where, **(extra or {})}.items():
            m &= self.f[col] == val
        if any_of:
            hit = pd.Series(False, index=self.f.index)
            for col, val in any_of:
                hit |= self.f[col] == val
            m &= hit
        if country:
            m &= self.f["country"] == country
        return m

    def _key_periods(self, key: str, fy: int) -> list[dict[str, Any]]:
        ck = ("periods", key, fy)
        if ck not in self._cache:
            if key == TOTAL_KEY:
                self._cache[ck] = _sum_periods([self._key_periods(s.key, fy) for s in TOTAL_SEGMENTS])
            else:
                seg = SEGMENT_BY_KEY[key]
                df = self.f[self._mask(seg.where, seg.country, any_of=seg.any_of) & (self.f["fy"] == fy)]
                self._cache[ck] = _periods(df)
        return self._cache[ck]

    def scope_periods(self, fy: int, *, seg: str = "MU", country: str | None = None, l3: str | None = None, mlg: str | None = None) -> list[dict[str, Any]]:
        """Periods of a segment, or of the MU narrowed to a country / Org Unit L3 / level group."""
        if seg != "MU" and (country or l3 or mlg):
            raise ValueError("only the MU can be narrowed by country, unit or level group")
        if not (country or l3 or mlg):
            return self._key_periods(seg, fy)
        base = self._mu_frame()
        m = base["fy"] == fy
        for col, val in (("l3", l3), ("mlg", mlg), ("country", country)):
            if val:
                m &= base[col] == val
        return _periods(base[m])

    def _mu_frame(self) -> pd.DataFrame:
        """The MU's rows, selected once: every unit / level / country cut starts from here, not from the whole export."""
        if "mu" not in self._cache:
            self._cache["mu"] = self.f[self._mask(MU_FILTER)]
        return self._cache["mu"]

    def fy_metrics(self, fy: int, *, q: int | None = None, **scope: Any) -> dict[str, Any]:
        """The year's figures of a scope; with ``q`` only that fiscal quarter's periods."""
        periods = self.scope_periods(fy, **scope)
        return _fy_from([p for p in periods if q is None or p["q"] == q])

    def seg_periods(self, fy: int, key: str, country: str | None = None) -> list[dict[str, Any]] | None:
        """A segment's periods, optionally inside one country (None if the segment does not exist there). The MU is the
        only segment that spans countries; ATC and GO are defined per country."""
        if key == TOTAL_KEY:
            return self.total_periods(fy, country)
        seg = SEGMENT_BY_KEY[key]
        if country is None or seg.country == country:
            return self._key_periods(key, fy)
        if seg.memo:  # a line of the MU inside one country
            return _periods(self.f[self._mask(seg.where, country, any_of=seg.any_of) & (self.f["fy"] == fy)])
        if seg.country is None:
            return self.scope_periods(fy, seg="MU", country=country)
        return None

    def total_periods(self, fy: int, country: str | None = None) -> list[dict[str, Any]]:
        """The five segments added up, or just their part in one country."""
        parts = [p for s in TOTAL_SEGMENTS if (p := self.seg_periods(fy, s.key, country)) is not None]
        return _sum_periods(parts)

    # ---- views ------------------------------------------------------------------------------------------------
    def meta_view(self) -> dict[str, Any]:
        cur = self._key_periods(TOTAL_KEY, self.fy)
        done = [p["label"] for p in cur if p["actual"]]
        return {
            "file": self.meta.file,
            "as_of": self.meta.as_of.isoformat(),
            "fy": self.fy,
            "fy_label": fy_label(self.fy),
            "prior_fy": self.prior,
            "prior_label": fy_label(self.prior),
            "actuals_through": done[-1] if done else None,
            "periods": [{"label": p["label"], "kind": p["kind"], "q": p["q"], "actual": p["actual"]} for p in cur],
        }

    def segments(self) -> dict[str, Any]:
        rows = [
            {"key": s.key, "label": s.label, "cur": self._fy_of(s.key, self.fy), "prior": self._fy_of(s.key, self.prior), "memo": s.memo}
            for s in SEGMENTS
        ]
        rows.append({"key": TOTAL_KEY, "label": TOTAL_LABEL, "cur": self._fy_of(TOTAL_KEY, self.fy), "prior": self._fy_of(TOTAL_KEY, self.prior), "memo": False})
        return {"meta": self.meta_view(), "rows": rows}

    def _fy_of(self, key: str, fy: int) -> dict[str, Any]:
        return _fy_from(self._key_periods(key, fy))

    def involuntary_by_country(self) -> dict[str, Any]:
        """Involuntary exits of the five segments by country and fiscal quarter (a quarter is “plan” if any month is)."""
        countries = ["Spain", "Portugal", "Andorra"]
        rows: list[dict[str, Any]] = []
        for c in countries:
            q_cur = [0.0] * 4
            q_actual = [True] * 4
            has = [False] * 4
            tot_cur = tot_prior = 0.0
            for fy, is_cur in ((self.fy, True), (self.prior, False)):
                # the MU narrowed to the country, plus the ATC / GO segments of that country
                seg_parts = [self._key_periods(s.key, fy) for s in TOTAL_SEGMENTS[1:] if s.country == c]
                parts = [_periods(self.f[self._mask(MU_FILTER, c) & (self.f["fy"] == fy)]), *seg_parts]
                for periods in parts:
                    for p in periods:
                        if is_cur:
                            q_cur[p["q"] - 1] += p["inv_a"]
                            has[p["q"] - 1] = True
                            q_actual[p["q"] - 1] = q_actual[p["q"] - 1] and p["actual"]
                        if is_cur:
                            tot_cur += p["inv_a"]
                        else:
                            tot_prior += p["inv_a"]
            if tot_cur == 0 and tot_prior == 0:
                continue
            rows.append({"label": c, "q": q_cur, "q_actual": [bool(a and h) for a, h in zip(q_actual, has, strict=True)], "cur": tot_cur, "prior": tot_prior})
        total = {
            "label": TOTAL_LABEL,
            "q": [sum(r["q"][i] for r in rows) for i in range(4)],
            "q_actual": [all(r["q_actual"][i] for r in rows) for i in range(4)],
            "cur": sum(r["cur"] for r in rows),
            "prior": sum(r["prior"] for r in rows),
            "total": True,
        }
        return {"meta": self.meta_view(), "rows": [*rows, total]}

    def evolution(self, seg: str = "MU", country: str | None = None, l3: str | None = None) -> dict[str, Any]:
        """Period by period of the plan year (and, aligned by position, the year before): start, end, joiners, exits, promotions."""
        cur = self.scope_periods(self.fy, seg=seg, country=country, l3=l3)
        prior = self.scope_periods(self.prior, seg=seg, country=country, l3=l3)
        label = (TOTAL_LABEL if seg == TOTAL_KEY else SEGMENT_BY_KEY[seg].label) + (f" · {l3}" if l3 else "")
        return {
            "meta": self.meta_view(),
            "segment": seg,
            "label": label + (f" · {country}" if country else ""),
            "points": cur,
            "prior_points": prior,
            "units": self.units() if seg == "MU" else [],
        }

    def dimension(self, dim: str) -> dict[str, Any]:
        """The MU by Org Unit L3, level group or country: the plan year against the year before, largest first."""
        ck = ("dimension", dim)
        if ck in self._cache:
            return self._cache[ck]
        col = {"unit": "l3", "level": "mlg", "country": "country"}[dim]
        base = self._mu_frame()
        hidden = _hidden_units() if dim == "unit" else frozenset()
        labels = sorted(v for v in base[col].unique() if v and v not in hidden and v not in ("nan", "None"))
        rows = []
        for v in labels:
            kw = {"unit": "l3", "level": "mlg", "country": "country"}[dim]
            cur = self.fy_metrics(self.fy, **{kw: v})
            prior = self.fy_metrics(self.prior, **{kw: v})
            if cur["end"] == 0 and prior["end"] == 0 and cur["beg"] == 0 and prior["beg"] == 0:
                continue
            rows.append({"label": "Not applicable" if v == "NA" else v, "key": v, "cur": cur, "prior": prior})
        rows.sort(key=lambda r: -(r["cur"]["end"] or r["cur"]["beg"]))
        if dim == "level":  # most senior first: the order of LEVEL_ORDER, not by size
            rows.sort(key=lambda r: LEVEL_ORDER.index(r["key"]) if r["key"] in LEVEL_ORDER else len(LEVEL_ORDER))
        if dim in ("level", "country"):
            for r in rows:  # each level / country opens into its Org Unit L3 (the units the portal shows), largest first
                kw = {"mlg": r["key"]} if dim == "level" else {"country": r["key"]}
                kids = []
                for u in self.units():
                    cur = self.fy_metrics(self.fy, l3=u, **kw)
                    prior = self.fy_metrics(self.prior, l3=u, **kw)
                    if any(m[k] for m in (cur, prior) for k in ("beg", "end", "tot_j", "tot_a", "promos")):
                        kids.append({"label": u, "key": u, "cur": cur, "prior": prior})
                kids.sort(key=lambda k: -(k["cur"]["end"] or k["cur"]["beg"]))
                r["children"] = kids
        if dim == "unit":
            levels = [*self.level_groups(), "NA"]
            for r in rows:  # each Org Unit L3 opens into its management levels (level groups), largest first
                kids = []
                for lv in levels:
                    cur = self.fy_metrics(self.fy, l3=r["key"], mlg=lv)
                    prior = self.fy_metrics(self.prior, l3=r["key"], mlg=lv)
                    if any(m[k] for m in (cur, prior) for k in ("beg", "end", "tot_j", "tot_a", "promos")):
                        kids.append({"label": "Not applicable" if lv == "NA" else lv, "key": lv, "cur": cur, "prior": prior})
                kids.sort(key=lambda k: LEVEL_ORDER.index(k["key"]) if k["key"] in LEVEL_ORDER else len(LEVEL_ORDER))
                r["children"] = kids
        out = {"meta": self.meta_view(), "dimension": dim, "rows": rows, "total": {"label": "MU (SPP)", "cur": self.fy_metrics(self.fy), "prior": self.fy_metrics(self.prior)}}
        self._cache[ck] = out  # shared between requests: callers never modify it
        return out

    # ---- Org Unit 2 / Org Unit 3 --------------------------------------------------------------------------------
    def org2_options(self) -> list[str]:
        """The Org Unit 2 of the five segments, in the order of the segments (SPP first)."""
        out: list[str] = []
        for s in TOTAL_SEGMENTS:
            if s.where["l2"] not in out:
                out.append(s.where["l2"])
        return out

    def org3_options(self, l2: str) -> list[str]:
        """The Org Unit 3 that can be listed inside an Org Unit 2: the MU's units for SPP (hidden ones never), the segment's unit otherwise."""
        if l2 == MU_FILTER["l2"]:
            return self.units()
        return sorted({s.where["l3"] for s in TOTAL_SEGMENTS if s.where["l2"] == l2 and "l3" in s.where})

    def segment_org3(self, key: str) -> list[str]:
        """The Org Unit 3 a segment can be narrowed to (hidden units never): the MU's units, the ones with Boslan people, or its own unit."""
        seg = SEGMENT_BY_KEY[key]
        if seg.where["l2"] == MU_FILTER["l2"]:
            if not seg.memo:
                return self.units()
            rows = self.f[self._mask(seg.where, any_of=seg.any_of)]
            return sorted(u for u in self.units() if u in set(rows["l3"]))
        return [seg.where["l3"]]

    def org_options(self) -> dict[str, Any]:
        """What the Org Unit 2 / Org Unit 3 filters offer overall, and inside each segment (they cross with the segment)."""
        return {
            "l2": self.org2_options(),
            "l3": {l2: self.org3_options(l2) for l2 in self.org2_options()},
            "segments": {s.key: {"l2": s.where["l2"], "l3": self.segment_org3(s.key)} for s in SEGMENTS},
            "levels": sorted(self.level_groups(), key=lambda v: LEVEL_ORDER.index(v) if v in LEVEL_ORDER else len(LEVEL_ORDER)),
        }

    def narrowed(self, fy: int, key: str, l2: str | None = None, l3: str | None = None, mlg: str | None = None, country: str | None = None) -> list[dict[str, Any]]:
        """The periods of a segment (or of the Total) narrowed by Org Unit 2, Org Unit 3, level group and country, all crossed: the
        segment's own rows that also match every filter. A filter the segment cannot satisfy (SPP in ATC, Portugal in ATC Spain) gives none."""
        ck = ("narrowed", fy, key, l2, l3, mlg, country)
        if ck in self._cache:
            return self._cache[ck]
        if key == TOTAL_KEY:
            out = _sum_periods([self.narrowed(fy, s.key, l2, l3, mlg, country) for s in TOTAL_SEGMENTS])
        else:
            seg = SEGMENT_BY_KEY[key]
            if (l2 and l2 != seg.where["l2"]) or (country and seg.country not in (None, country)):
                out = []
            else:
                extra = {k: v for k, v in (("l3", l3), ("mlg", mlg)) if v}
                m = self._mask(seg.where, seg.country or country, extra, seg.any_of) & (self.f["fy"] == fy)
                out = _periods(self.f[m])
        self._cache[ck] = out
        return out

    def scoped_periods(self, fy: int, segment: str = TOTAL_KEY, l2: str | None = None, l3: str | None = None, country: str | None = None, mlg: str | None = None) -> list[dict[str, Any]]:
        """``narrowed`` after checking the combination makes sense: ValueError when an Org Unit 3 has no Org Unit 2 under the Total, or
        does not belong to the segment / Org Unit 2 chosen."""
        if segment == TOTAL_KEY:
            if l3 and not l2:
                raise ValueError("An Org Unit 3 needs its Org Unit 2")
            if l3 and l3 not in self.org3_options(l2 or ""):
                raise ValueError(f"{l2} has no figures in the unit {l3}")
        else:
            seg = SEGMENT_BY_KEY[segment]
            if l2 and l2 != seg.where["l2"]:
                raise ValueError(f"{seg.label} is not in {l2}")
            if l3 and l3 not in self.segment_org3(segment):
                raise ValueError(f"{seg.label} has no figures in the unit {l3}")
        return self.narrowed(fy, segment, l2, l3, mlg, country)

    def selection_segments(self, segment: str = TOTAL_KEY, l2: str | None = None, l3: str | None = None, mlg: str | None = None, country: str | None = None) -> dict[str, Any]:
        """The segments table narrowed by the filters (a segment with no people left is dropped); the Total row is the selection's own."""

        def act(seg: str, a2: str | None, a3: str | None) -> dict[str, Any]:
            """The part of the year already closed (the actual periods, no forecast), for the same cut, plus the inorganic joiners
            of the month in progress at the export date (the acquisitions already announced for it); nothing else of that month."""
            per = self.narrowed(self.fy, seg, a2, a3, mlg, country)
            closed = [p for p in per if p["actual"]]
            nxt = next((p for p in per if not p["actual"] and p["kind"] == "month"), None)
            if closed and nxt:
                keep = {**nxt, **{k: 0.0 for k in FLOWS if k != "inorg_j"}, "end": closed[-1]["end"]}
                closed = [*closed, keep]
            return _fy_from(closed)

        by_unit = not l3 and segment in (TOTAL_KEY, "MU", "BOSLAN") and (l2 == MU_FILTER["l2"] or segment in ("MU", "BOSLAN"))
        if by_unit:  # the MU (SPP): the table opens by Org Unit 3, largest first (hidden units are not listed but stay in the Total)
            units = self.units() if segment != "BOSLAN" else self.segment_org3("BOSLAN")
            rows = []
            for u in units:
                cur = _fy_from(self.narrowed(self.fy, segment, MU_FILTER["l2"], u, mlg, country))
                prior = _fy_from(self.narrowed(self.prior, segment, MU_FILTER["l2"], u, mlg, country))
                if any(m[x] for m in (cur, prior) for x in ("beg", "end", "tot_j", "tot_a", "promos")):
                    rows.append({"key": u, "label": u, "cur": cur, "prior": prior, "act": act(segment, MU_FILTER["l2"], u), "memo": False})
            rows.sort(key=lambda r: -(r["cur"]["end"] or r["cur"]["beg"]))
            tl = self.narrowed
            rows.append({"key": TOTAL_KEY, "label": TOTAL_LABEL, "cur": _fy_from(tl(self.fy, segment, l2, None, mlg, country)), "prior": _fy_from(tl(self.prior, segment, l2, None, mlg, country)), "act": act(segment, l2, None), "memo": False})
            return {"meta": self.meta_view(), "by": "unit", "rows": rows}
        keys = [s.key for s in SEGMENTS if segment == TOTAL_KEY or s.key == segment]
        rows = []
        for k in keys:
            cur = _fy_from(self.narrowed(self.fy, k, l2, l3, mlg, country))
            prior = _fy_from(self.narrowed(self.prior, k, l2, l3, mlg, country))
            if any(m[x] for m in (cur, prior) for x in ("beg", "end", "tot_j", "tot_a", "promos")):
                rows.append({"key": k, "label": SEGMENT_BY_KEY[k].label, "cur": cur, "prior": prior, "act": act(k, l2, l3), "memo": SEGMENT_BY_KEY[k].memo})
        tk = segment
        rows.append({"key": TOTAL_KEY, "label": TOTAL_LABEL, "cur": _fy_from(self.narrowed(self.fy, tk, l2, l3, mlg, country)), "prior": _fy_from(self.narrowed(self.prior, tk, l2, l3, mlg, country)), "act": act(tk, l2, l3), "memo": False})
        return {"meta": self.meta_view(), "by": "segment", "rows": rows}

    def partners_plan(self) -> pd.DataFrame:
        """The plan of the export by Org Unit L1-L3, country and fiscal quarter, for the Talent Acquisition «Partners» sheet:
        ``atp`` = Organic Joiners of the plan year, ``at`` = voluntary + involuntary attrition, ``h26`` = Organic Joiners of the year before."""
        f = self.f

        def piece(fy: int, metrics: tuple[str, ...], name: str) -> pd.Series:
            g = f[(f["fy"] == fy) & f["metric"].isin(metrics) & f["q"].between(1, 4)]
            return g.groupby(["l1", "l2", "l3", "country", "q"])["value"].sum().rename(name)

        out = pd.concat(
            [piece(self.fy, ("Organic Joiners",), "atp"), piece(self.fy, ("Voluntary Attrition", "Involuntary Attrition"), "at"), piece(self.prior, ("Organic Joiners",), "h26")],
            axis=1,
        ).fillna(0.0)
        out = out.reset_index()
        out["q"] = "Q" + out["q"].astype(int).astype(str)
        return out

    def units(self) -> list[str]:
        """Org Unit L3 names of the MU that can be listed (hidden units are not)."""
        hidden = _hidden_units()
        base = self.f[self._mask(MU_FILTER)]
        return sorted(v for v in base["l3"].unique() if v and v not in hidden and v not in ("nan", "None"))

    def hidden_in_data(self) -> list[str]:
        hidden = _hidden_units()
        base = self.f[self._mask(MU_FILTER)]
        return sorted(v for v in base["l3"].unique() if v in hidden)

    def level_groups(self) -> list[str]:
        base = self.f[self._mask(MU_FILTER)]
        return sorted(v for v in base["mlg"].unique() if v and v not in ("NA", "nan", "None"))


def _hidden_units() -> frozenset[str]:
    from app.cargable import views

    return views.hidden_units()


def as_date(s: str) -> date:
    return date.fromisoformat(s)
