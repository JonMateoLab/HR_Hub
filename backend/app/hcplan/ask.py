"""Ask of the HC Plan: a question in English, Spanish or Portuguese answered from the engine (deterministic, no LLM).

A question is read by pieces: WHAT is asked (headcount, joiners, exits, promotions…), ABOUT WHAT (a segment, a country, an
Org Unit L3, a level group, a quarter, a fiscal year) and HOW it is cut (by segment, country, unit, level, quarter, month).
Names come from the data; keywords of the three languages sit side by side. Answers are always in English, in the same shape
as the Chargeability Ask (``kit.result``), so the portal renders both with the same page.
"""

from __future__ import annotations

import difflib
import re
from typing import Any

from app.cargable.fmt import num, pp
from app.cargable.kit import fact, norm, result
from app.hcplan.engine import (
    LEVEL_ORDER,
    MONTH_ABBR,
    SEGMENT_BY_KEY,
    SEGMENTS,
    TOTAL_LABEL,
    TOTAL_SEGMENTS,
    Plan,
    _fy_from,
    _sum_periods,
    fy_label,
)
from app.hr_semantic import load

_CAT = load("hc-plan")  # keywords, countries and levels: config/hr_semantic/hc-plan/vocabulary.yaml
COUNTRIES = dict(_CAT.vocabulary["countries"])

# keyword groups on normalised text (lower-case, no accents): English | Spanish | Portuguese
P_PROMO = re.compile(_CAT.pattern("promo"))
P_INVOL = re.compile(_CAT.pattern("invol"))
P_VOL = re.compile(_CAT.pattern("vol"))
P_ATTR = re.compile(_CAT.pattern("attr"))
P_JOIN = re.compile(_CAT.pattern("join"))
P_INORG = re.compile(_CAT.pattern("inorg"))
P_ORG = re.compile(_CAT.pattern("org"))
P_HC = re.compile(_CAT.pattern("hc"))
P_RATE = re.compile(_CAT.pattern("rate"))
P_EVOL = re.compile(_CAT.pattern("evol"))
P_QUARTERLY = re.compile(_CAT.pattern("quarterly"))
P_RANK_HI = re.compile(_CAT.pattern("rank_hi"))
P_RANK_LO = re.compile(_CAT.pattern("rank_lo"))
P_BY_COUNTRY = re.compile(_CAT.pattern("by_country"))
P_BY_UNIT = re.compile(_CAT.pattern("by_unit"))
P_BY_LEVEL = re.compile(_CAT.pattern("by_level"))
P_BY_SEG = re.compile(_CAT.pattern("by_seg"))
P_WHY = re.compile(_CAT.pattern("why"))
P_UP = re.compile(_CAT.pattern("up"))
P_DOWN = re.compile(_CAT.pattern("down"))
P_FY_PRIOR = re.compile(_CAT.pattern("fy_prior"))
P_FY_CUR = re.compile(_CAT.pattern("fy_cur"))
P_SEG_ATC = re.compile(_CAT.pattern("seg_atc"))
P_SEG_MU = re.compile(_CAT.pattern("seg_mu"))
P_SEG_TOTAL = re.compile(_CAT.pattern("seg_total"))
P_QUARTER = re.compile(_CAT.pattern("quarter"))
_QWORD = dict(_CAT.vocabulary["quarter_words"])
# Spanish / Portuguese words for the levels, and the words typos are corrected against
_LEVEL_ALIASES = tuple((a["pattern"], a["level"]) for a in _CAT.vocabulary["level_aliases"])
LEVELS = list(_CAT.vocabulary["levels"])

SUGGESTIONS = [
    "How many people do we have and how will it change?",
    "Which unit has the highest attrition rate?",
    "How many joiners are planned by segment?",
    "How has headcount evolved by month?",
    "Where are the involuntary exits?",
]


def _digits(x: float | None) -> str:
    return "No data" if x is None else num(x, 0)


def _signed(x: float | None) -> str:
    return "No data" if x is None else ("+" if x > 0 else "") + num(x, 0)


def _rate(x: float | None) -> str:
    return "No data" if x is None else f"{num(x)} %"


def _signed_pct(x: float | None) -> str:
    return "No data" if x is None else ("+" if x > 0 else "") + f"{num(x)} %"


def _fact(v: float | None, unit: str, disp: str) -> dict[str, Any]:
    return fact(v, unit, disp)


def _chg(cur: float, prior: float) -> tuple[float, float | None]:
    return cur - prior, ((cur / prior - 1) * 100 if prior else None)


# ---- reading ----------------------------------------------------------------------------------------------------
def _plain(s: str) -> str:
    """Lower-case, no accents, «&» as «and», single spaces: the form names are compared in."""
    return re.sub(r"\s+", " ", norm(s).replace("&", " and ")).strip()


def _alias_and_typos(text: str, vocab: set[str]) -> str:
    """Level words of the other languages, and one-letter slips («consultanst» is «consultant»), so the name is found."""
    for pat, word in _LEVEL_ALIASES:
        text = re.sub(pat, word, text)
    out = []
    for w in text.split(" "):
        if len(w) >= 6 and w.isalpha() and w not in vocab:
            close = difflib.get_close_matches(w, vocab, n=1, cutoff=0.84)
            if close and abs(len(close[0]) - len(w)) <= 2:
                w = close[0]
        out.append(w)
    return " ".join(out)


def _mask_spans(text: str, spans: list[tuple[int, int]]) -> str:
    out = list(text)
    for a, b in spans:
        for i in range(a, b):
            out[i] = " "
    return "".join(out)


def _find_names(text: str, names: list[str]) -> tuple[list[str], list[tuple[int, int]]]:
    """Names of the data present in the text (longest first, so «Senior Manager» wins over «Manager»)."""
    found: list[str] = []
    spans: list[tuple[int, int]] = []
    for name in sorted(names, key=lambda n: -len(n)):
        pat = r"(?<![a-z0-9])" + re.escape(_plain(name)).replace(r"\ ", r"\s+") + r"s?(?![a-z0-9])"  # «Managers» is «Manager»
        for m in re.finditer(pat, _mask_spans(text, spans)):
            found.append(name)
            spans.append(m.span())
            break
    return found, spans


# month names of the three languages -> month number (a question about «October» is answered for that month)
_MONTH_NAMES = {
    **{n: i + 1 for i, n in enumerate("january february march april may june july august september october november december".split())},
    **{n: i + 1 for i, n in enumerate("enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split())},
    **{n: i + 1 for i, n in enumerate("janeiro fevereiro marco abril maio junho julho agosto setembro outubro novembro dezembro".split())},
}
_MONTHS = set(
    "january february march april may june july august september october november december enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre "
    "janeiro fevereiro marco maio junho julho setembro outubro dezembro".split()
)


def _unknown_names(question: str, plan: Plan) -> list[str]:
    """Capitalised words in the middle of a question that are no name of the data: «Keepler» is below Org Unit L3, so the
    answer must say it was not found, not quietly answer about something else. Acronyms and quarter / year tags are left alone."""
    known: set[str] = set()
    for name in [*plan.units(), *LEVELS, *COUNTRIES, "Global Operations", "Technology", "Industry and Process", "Market Unit", "Advanced Technology Center"]:
        known.update(_plain(name).split())
    words = re.findall(r"[A-Za-zÀ-ÿ][\w&'\-]*", question)
    out: list[str] = []
    for i, w in enumerate(words):
        if i == 0 or not w[0].isupper() or w.isupper() or len(w) <= 3 or re.fullmatch(r"(?:FY|Q)\d+", w):
            continue
        p = _plain(w)
        if p in known or p.rstrip("s") in known or p in _MONTHS:
            continue
        out.append(w)
    return out


class Read:
    """What a question asks for."""

    def __init__(self, plan: Plan, question: str):
        self.q = question
        vocab = {w for n in [*plan.units(), *LEVELS, *COUNTRIES] for w in _plain(n).split() if len(w) >= 6 and w.isalpha()}
        tt = _alias_and_typos(_plain(question), vocab)  # «&» and «and» alike, no accents, single spaces, typos mended
        self.hidden_hit: list[str] = []
        by_plain = {_plain(u): u for u in plan.units()}
        units, spans = _find_names(tt, list(by_plain))
        self.units = [by_plain[u] for u in units]
        # hidden units are recognised only to refuse them
        from app.cargable import views

        for h in sorted(views.hidden_units()):
            if re.search(r"(?<![a-z0-9])" + re.escape(_plain(h)).replace(r"\ ", r"\s+") + r"(?![a-z0-9])", tt):
                self.hidden_hit.append(h)
        rest = _mask_spans(tt, spans)
        self.levels, lspans = _find_names(rest, LEVELS)
        rest = _mask_spans(rest, lspans)
        self.rest = rest
        self.country = next((v for k, v in COUNTRIES.items() if re.search(rf"\b{k}\b", rest)), None)
        orig = question
        self.atc = bool(P_SEG_ATC.search(rest))
        self.go = bool(re.search(r"\bGO\b", orig)) or bool(re.search(r"global operations|\bgo (?:spain|espana|portugal)\b", rest))
        self.mu = bool(P_SEG_MU.search(rest))
        self.total = bool(P_SEG_TOTAL.search(rest))
        m = P_QUARTER.search(rest)
        self.quarter: int | None = None
        if m:
            self.quarter = int(m.group(1)) if m.group(1) else _QWORD.get(next(g for g in m.groups()[1:] if g), None)
        self.fy = plan.prior if P_FY_PRIOR.search(rest) and not P_FY_CUR.search(rest) else plan.fy
        self.fy_given = bool(P_FY_PRIOR.search(rest) or P_FY_CUR.search(rest))
        self.metric = self._metric(rest)
        self.org = bool(P_ORG.search(rest))
        self.inorg = bool(P_INORG.search(rest))
        self.rate = bool(P_RATE.search(rest))
        self.evol = bool(P_EVOL.search(rest))
        self.quarterly = bool(P_QUARTERLY.search(rest))
        self.hi = bool(P_RANK_HI.search(rest))
        self.lo = bool(P_RANK_LO.search(rest))
        self.group = self._group(rest)
        self.unknown = _unknown_names(question, plan)
        self.why = bool(P_WHY.search(rest))
        self.up = bool(P_UP.search(rest))
        self.down = bool(P_DOWN.search(rest))
        self.month: int | None = next((n for name, n in _MONTH_NAMES.items() if re.search(rf"\b{name}\b", rest)), None)

    @staticmethod
    def _metric(t: str) -> str | None:
        if P_PROMO.search(t):
            return "promos"
        if P_INVOL.search(t):
            return "inv_a"
        if P_VOL.search(t):
            return "vol_a"
        if P_ATTR.search(t):
            return "tot_a"
        if P_JOIN.search(t) or P_INORG.search(t):
            return "inorg_j" if P_INORG.search(t) else ("org_j" if P_ORG.search(t) else "tot_j")
        if P_HC.search(t):
            return "hc"
        return None

    @staticmethod
    def _group(t: str) -> str | None:
        for pat, g in ((P_BY_COUNTRY, "country"), (P_BY_UNIT, "unit"), (P_BY_LEVEL, "level"), (P_BY_SEG, "segment")):
            if pat.search(t):
                return g
        if re.search(r"which country|what country|cual pais|qual pais", t):
            return "country"
        if re.search(r"which segment|what segment|cual segmento|qual segmento", t):
            return "segment"
        return None


# ---- computing --------------------------------------------------------------------------------------------------
def _row(label: str, plan: Plan, periods_cur: list[dict], periods_prior: list[dict], q: int | None) -> dict[str, Any]:
    def pick(ps: list[dict]) -> dict[str, Any]:
        return _fy_from([p for p in ps if q is None or p["q"] == q])

    return {"label": label, "cur": pick(periods_cur), "prior": pick(periods_prior)}


def _segment_rows(plan: Plan, read: Read) -> list[dict[str, Any]]:
    country = read.country
    keys = [s.key for s in TOTAL_SEGMENTS]
    picked = [k for k, on in (("MU", read.mu), ("ATC", read.atc), ("GO", read.go)) if on]
    if picked:
        keys = [s.key for s in TOTAL_SEGMENTS if s.key == "MU" and "MU" in picked or s.key.startswith("ATC") and "ATC" in picked or s.key.startswith("GO") and "GO" in picked]
    rows = []
    for k in keys:
        cur = plan.seg_periods(plan.fy, k, country)
        prior = plan.seg_periods(plan.prior, k, country)
        if cur is None or prior is None:
            continue
        label = SEGMENT_BY_KEY[k].label + (f" · {country}" if country and SEGMENT_BY_KEY[k].country is None else "")
        rows.append({**_row(label, plan, cur, prior, read.quarter), "key": k, "cur_p": cur, "prior_p": prior})
    return rows


def _total_row(plan: Plan, read: Read, rows: list[dict[str, Any]]) -> dict[str, Any]:
    cur = _sum_periods([r["cur_p"] for r in rows])
    prior = _sum_periods([r["prior_p"] for r in rows])
    return _row(TOTAL_LABEL, plan, cur, prior, read.quarter)


def _dim_rows(plan: Plan, read: Read, group: str) -> list[dict[str, Any]]:
    rows = []
    if group == "country":
        for c in ("Spain", "Portugal", "Andorra"):
            cur, prior = plan.total_periods(plan.fy, c), plan.total_periods(plan.prior, c)
            if cur or prior:
                r = _row(c, plan, cur, prior, read.quarter)
                if r["cur"]["beg"] or r["prior"]["beg"] or r["cur"]["end"]:
                    rows.append(r)
        return rows
    if group == "unit":
        for u in plan.units():
            r = _row(u, plan, plan.scope_periods(plan.fy, l3=u, country=read.country), plan.scope_periods(plan.prior, l3=u, country=read.country), read.quarter)
            if r["cur"]["beg"] or r["prior"]["beg"] or r["cur"]["end"] or r["prior"]["end"]:
                rows.append(r)
        return rows
    if group == "level":
        for lv in plan.level_groups():
            r = _row(lv, plan, plan.scope_periods(plan.fy, mlg=lv, country=read.country), plan.scope_periods(plan.prior, mlg=lv, country=read.country), read.quarter)
            if r["cur"]["beg"] or r["prior"]["beg"] or r["cur"]["end"] or r["prior"]["end"]:
                rows.append(r)
        return rows
    return rows


METRIC_NAME = dict(_CAT.vocabulary["metric_names"])


def _level_rank(level: str) -> int:
    """Seniority order of the management levels (the one Explore uses)."""
    name = "NA" if level == "Not applicable" else level
    return LEVEL_ORDER.index(name) if name in LEVEL_ORDER else len(LEVEL_ORDER)


def _has_people(row: dict[str, Any]) -> bool:
    return any(m[k] for m in (row["cur"], row["prior"]) for k in ("beg", "end", "tot_j", "tot_a", "promos"))


def _value(m: dict[str, Any], metric: str) -> float:
    return m["end"] if metric == "hc" else m[metric]


def _rate_key(metric: str) -> str | None:
    return {"tot_a": "attr_rate", "vol_a": "vol_rate", "inv_a": "inv_rate", "promos": "promo_rate"}.get(metric)


def _columns(metric: str, cur_l: str, prior_l: str, want_rate: bool) -> list[str]:
    if metric == "hc":
        return [f"Start {cur_l}", f"End {cur_l} (plan)", f"End {prior_l}", f"Change vs {prior_l} end", "Change %"]
    cols = [cur_l, prior_l, "Change", "Change %"]
    rk = _rate_key(metric)
    if rk:
        cols += [f"Rate {cur_l}", f"Rate {prior_l}", "Rate change"]
    if metric == "tot_j":
        cols = [cur_l, "of which organic", "of which inorganic", prior_l, "Change", "Change %"]
    if metric == "tot_a":
        cols = [cur_l, "Voluntary", "Involuntary", f"Rate {cur_l}", prior_l, f"Rate {prior_l}", "Rate change"]
    return cols


def _cells(metric: str, r: dict[str, Any], cur_l: str, prior_l: str) -> dict[str, Any]:
    c, p = r["cur"], r["prior"]
    if metric == "hc":
        d, dp = _chg(c["end"], p["end"])
        return {
            f"Start {cur_l}": _fact(c["beg"], "FTE", _digits(c["beg"])),
            f"End {cur_l} (plan)": _fact(c["end"], "FTE", _digits(c["end"])),
            f"End {prior_l}": _fact(p["end"], "FTE", _digits(p["end"])),
            f"Change vs {prior_l} end": _fact(d, "FTE", _signed(d)),
            "Change %": _fact(dp, "%", _signed_pct(dp)),
        }
    v, pv = _value(c, metric), _value(p, metric)
    d, dp = _chg(v, pv)
    cells: dict[str, Any] = {
        cur_l: _fact(v, "people", _digits(v)),
        prior_l: _fact(pv, "people", _digits(pv)),
        "Change": _fact(d, "people", _signed(d)),
        "Change %": _fact(dp, "%", _signed_pct(dp)),
    }
    rk = _rate_key(metric)
    if rk:
        cells[f"Rate {cur_l}"] = _fact(c[rk], "%", _rate(c[rk]))
        cells[f"Rate {prior_l}"] = _fact(p[rk], "%", _rate(p[rk]))
        dr = None if c[rk] is None or p[rk] is None else c[rk] - p[rk]
        cells["Rate change"] = _fact(dr, "pp", pp(dr))
    if metric == "tot_j":
        cells["of which organic"] = _fact(c["org_j"], "people", _digits(c["org_j"]))
        cells["of which inorganic"] = _fact(c["inorg_j"], "people", _digits(c["inorg_j"]))
    if metric == "tot_a":
        cells["Voluntary"] = _fact(c["vol_a"], "people", _digits(c["vol_a"]))
        cells["Involuntary"] = _fact(c["inv_a"], "people", _digits(c["inv_a"]))
    return cells


def _table(cid: str, title: str, metric: str, rows: list[dict[str, Any]], total: dict[str, Any] | None, cur_l: str, prior_l: str, rate: bool) -> dict[str, Any]:
    cols = _columns(metric, cur_l, prior_l, rate)
    out = {
        "id": cid,
        "type": "table",
        "title": title,
        "columns": cols,
        "rows": [{"label": r["label"], "values": _cells(metric, r, cur_l, prior_l)} for r in rows],
        "rows_total": len(rows),
    }
    if total:
        out["total"] = _cells(metric, total, cur_l, prior_l)
    return out


def _evolution_table(plan: Plan, label: str, periods: list[dict]) -> dict[str, Any]:
    cols = ["Start", "End", "Joiners", "Exits", "Promotions", "Type"]
    rows = []
    for p in periods:
        rows.append(
            {
                "label": p["label"],
                "values": {
                    "Start": _fact(p["beg"], "FTE", _digits(p["beg"])),
                    "End": _fact(p["end"], "FTE", _digits(p["end"])),
                    "Joiners": _fact(p["tot_j"], "people", _digits(p["tot_j"])),
                    "Exits": _fact(p["tot_a"], "people", _digits(p["tot_a"])),
                    "Promotions": _fact(p["promos"], "people", _digits(p["promos"])),
                    "Type": _fact(None, "", "Actual" if p["actual"] else "Plan"),
                },
            }
        )
    return {"id": "evolution", "type": "table", "title": f"{label}: period by period, {fy_label(plan.fy)}", "columns": cols, "rows": rows, "rows_total": len(rows)}


def _quarter_periods(periods: list[dict]) -> list[dict]:
    out = []
    for q in (1, 2, 3, 4):
        ps = [p for p in periods if p["q"] == q]
        if not ps:
            continue
        o = {"label": f"Q{q}", "q": q, "beg": ps[0]["beg"], "end": ps[-1]["end"], "actual": all(p["actual"] for p in ps)}
        for k in ("org_j", "inorg_j", "vol_a", "inv_a", "promos"):
            o[k] = sum(p[k] for p in ps)
        o["tot_j"] = o["org_j"] + o["inorg_j"]
        o["tot_a"] = o["vol_a"] + o["inv_a"]
        out.append(o)
    return out


# ---- answering --------------------------------------------------------------------------------------------------
def _refuse(question: str, why: str) -> dict[str, Any]:
    return result(md=why, understood=question.strip().rstrip("?"), components=[], tools=[], steps=SUGGESTIONS[:3], outcome="unsupported")


def answer(question: str, plan: Plan) -> dict[str, Any]:
    r = Read(plan, question)
    if r.hidden_hit:
        names = " and ".join(r.hidden_hit)
        return _refuse(question, f"Figures for {names} are not shown in this portal.")
    if r.unknown:
        names = ", ".join(f"«{n}»" for n in r.unknown)
        return _refuse(
            question,
            f"I did not find {names} among the segments, countries, Org Unit L3 units or level groups of the export. Names below Org Unit L3 are not available here. "
            f"The units are: {', '.join(plan.units())}.",
        )
    metric = r.metric
    cur_l, prior_l = fy_label(plan.fy), fy_label(plan.prior)
    if r.fy_given and r.fy == plan.prior:
        return _refuse(question, f"Only {fy_label(plan.fy)} against {fy_label(plan.prior)} is available in this export. Ask about {fy_label(plan.fy)} (the plan) and the answer shows {fy_label(plan.prior)} next to it.")
    if metric is None and not (r.evol or r.quarterly):
        if r.units or r.country or r.atc or r.go or r.mu or r.levels or r.group or r.total:
            metric = "hc"
        else:
            return _refuse(
                question,
                "I did not understand that. I can answer about headcount, joiners, exits (voluntary and involuntary), promotions and attrition rates, "
                f"of the segments, countries, Org Units and level groups, for {fy_label(plan.fy)} against {fy_label(plan.prior)}.",
            )
    metric = metric or "hc"
    assumptions = [
        f"{fy_label(plan.fy)} is the plan: actuals through {plan.meta_view()['actuals_through']} and the plan after that (ATP export of {plan.meta.as_of.isoformat()})."
    ]
    q = r.quarter
    if q:
        assumptions.append(f"Figures for Q{q} are those of the quarter; its rates are for the quarter, not annualised.")
    tools: list[dict[str, Any]] = [{"tool": "hcplan.engine", "args": {"metric": metric, "fy": plan.fy, "quarter": q}}]

    if r.why:
        return _why(plan, r, metric, assumptions, tools)

    # one month of the plan year
    if r.month:
        periods, label = _scoped_periods(plan, r)
        hit = [p for p in periods if p["kind"] == "month" and MONTH_ABBR[r.month - 1] == p["label"][:3]]
        if not hit:
            known = ", ".join(p["label"] for p in periods if p["kind"] == "month")
            return _refuse(question, f"The export has no figures for that month of {fy_label(plan.fy)}: it has {known}; after that the plan comes as quarter totals (Q3, Q4).")
        p = hit[0]
        value = p["end"] if metric == "hc" else p[metric]
        kind = "actual" if p["actual"] else "plan"
        if metric == "hc":
            md = f"{label}: {_digits(p['end'])} people at the end of {p['label']} ({kind}), {_signed(p['end'] - p['beg'])} in the month; it started at {_digits(p['beg'])}."
        else:
            md = f"{label}: {_digits(value)} {METRIC_NAME[metric]} in {p['label']} ({kind})."
        comp = _evolution_table(plan, label, [p])
        comp["title"] = f"{label}: {p['label']} ({kind})"
        return result(md=md, understood=f"{METRIC_NAME[metric]}, {label}, {p['label']}", components=[comp], tools=tools, steps=_next(metric, r)) | {"assumptions": assumptions}

    # a time series: by month, or by quarter
    if r.evol or r.quarterly:
        periods, label = _scoped_periods(plan, r)
        comps = []
        if r.quarterly and not r.evol:
            qp = _quarter_periods(periods)
            comps.append(_evolution_table(plan, label, qp))
            comps[0]["title"] = f"{label}: by quarter, {fy_label(plan.fy)}"
        else:
            comps.append(_evolution_table(plan, label, periods))
        first, last = periods[0], periods[-1]
        d = last["end"] - first["beg"]
        series_ps = _quarter_periods(periods) if (r.quarterly and not r.evol) else periods
        if r.metric and r.metric != "hc":
            per = r.metric
            kind = "quarter" if r.quarterly and not r.evol else "period"
            parts = ", ".join(f"{p['label']} {_digits(p[per])}" for p in series_ps)
            md = f"{label}: {_digits(sum(p[per] for p in periods))} {METRIC_NAME[r.metric]} in {fy_label(plan.fy)}. By {kind}: {parts}."
            return result(md=md, understood=f"{METRIC_NAME[r.metric]}, {label}, {fy_label(plan.fy)} by {kind}", components=comps, tools=tools, steps=_next(metric, r)) | {"assumptions": assumptions}
        md = (
            f"{label}: headcount goes from {_digits(first['beg'])} at the start of {fy_label(plan.fy)} to {_digits(last['end'])} at the end ({_signed(d)}), "
            f"with {_digits(sum(p['tot_j'] for p in periods))} joiners and {_digits(sum(p['tot_a'] for p in periods))} exits in the year."
        )
        low = min(periods, key=lambda p: p["end"])
        md += f" The lowest point is {low['label']} ({_digits(low['end'])})."
        return result(md=md, understood=f"{label}, {fy_label(plan.fy)} by {'quarter' if r.quarterly and not r.evol else 'period'}", components=comps, tools=tools, steps=_next(metric, r)) | {"assumptions": assumptions}

    # a cut: by segment / country / unit / level, or a single named scope
    group = r.group
    rows: list[dict[str, Any]]
    total: dict[str, Any] | None = None
    title_by = "segment"
    listed = False  # True when the rows ARE the named units / levels (a comparison), not a breakdown of one of them
    if r.units and (r.levels or group == "level"):
        title_by = "level"
        levels = sorted(r.levels or [*plan.level_groups(), "NA"], key=_level_rank)
        rows = []
        for u in r.units:
            for lv in levels:
                shown = "Not applicable" if lv == "NA" else lv
                label = f"{shown} · {u}" if (r.levels or len(r.units) > 1) else shown
                row = _row(label, plan, plan.scope_periods(plan.fy, l3=u, mlg=lv, country=r.country), plan.scope_periods(plan.prior, l3=u, mlg=lv, country=r.country), q)
                if _has_people(row):
                    rows.append(row)
        listed = bool(r.levels)
        cur_u = [plan.scope_periods(plan.fy, l3=u, country=r.country) for u in r.units]
        prior_u = [plan.scope_periods(plan.prior, l3=u, country=r.country) for u in r.units]
        total = _row(r.units[0] if len(r.units) == 1 else " and ".join(r.units), plan, _sum_periods(cur_u), _sum_periods(prior_u), q)
    elif len(r.levels) == 1 and not r.units and group == "unit":
        lv = r.levels[0]
        title_by = "unit"
        rows = []
        for u in plan.units():
            row = _row(u, plan, plan.scope_periods(plan.fy, l3=u, mlg=lv, country=r.country), plan.scope_periods(plan.prior, l3=u, mlg=lv, country=r.country), q)
            if _has_people(row):
                rows.append(row)
        total = _row(f"{lv} · MU (SPP)", plan, plan.scope_periods(plan.fy, mlg=lv, country=r.country), plan.scope_periods(plan.prior, mlg=lv, country=r.country), q)
    elif r.units or r.levels:
        title_by = "unit" if r.units else "level"
        names = r.units or r.levels
        rows = []
        for n in names:
            kw = {"l3": n} if r.units else {"mlg": n}
            rows.append(_row(n + (f" · {r.country}" if r.country else ""), plan, plan.scope_periods(plan.fy, country=r.country, **kw), plan.scope_periods(plan.prior, country=r.country, **kw), q))
        listed = True
        if group in ("unit", "level", "country"):
            rows = _dim_rows(plan, r, group)
            title_by = group
            listed = False
        total = _row("MU (SPP)", plan, plan.scope_periods(plan.fy, country=r.country), plan.scope_periods(plan.prior, country=r.country), q)
    elif group in ("unit", "level", "country"):
        rows = _dim_rows(plan, r, group)
        title_by = group
        if group == "country":
            total = _row(TOTAL_LABEL, plan, plan.total_periods(plan.fy), plan.total_periods(plan.prior), q)
        else:
            total = _row("MU (SPP)", plan, plan.scope_periods(plan.fy, country=r.country), plan.scope_periods(plan.prior, country=r.country), q)
    else:
        rows = _segment_rows(plan, r)
        if not rows:
            return _refuse(question, "That segment has no figures in the country you named.")
        total = _total_row(plan, r, rows) if len(rows) > 1 else None
    if not rows:
        return _refuse(question, "There are no figures for that selection.")

    # rank when the question asks «which / highest / lowest»
    key = (lambda x: x["cur"][_rate_key(metric)] or 0) if (r.rate and _rate_key(metric)) else (lambda x: _value(x["cur"], metric))
    ranking = bool((r.hi or r.lo) and len(rows) > 1)
    if ranking:
        rows = sorted(rows, key=key, reverse=not r.lo)
    elif title_by == "level":
        rows = sorted(rows, key=lambda x: _level_rank(x["label"].split(" · ")[0]))  # most senior first, as in Explore
    elif title_by in ("unit", "country"):
        rows = sorted(rows, key=lambda x: -_value(x["cur"], metric))
    use_rate = bool(r.rate and _rate_key(metric))
    name = METRIC_NAME[metric]
    where = f" · {r.country}" if r.country and not title_by == "country" else ""
    qtxt = f" in Q{q}" if q else ""
    title = f"{name[0].upper() + name[1:]} by {title_by}{where}{qtxt}, {cur_l} against {prior_l}"
    comps = [_table("hcplan", title, metric, rows, total, cur_l, prior_l, use_rate)]
    md = _sentence(plan, metric, rows, total, listed, r, use_rate, cur_l, prior_l, qtxt, title_by)
    understood = f"{name}{where}{qtxt}, {cur_l} against {prior_l}, by {title_by}"
    return result(md=md, understood=understood, components=comps, tools=tools, steps=_next(metric, r)) | {"assumptions": assumptions}


def _scoped_periods(plan: Plan, r: Read, fy: int | None = None) -> tuple[list[dict], str]:
    """The periods for a time-series question: one named segment/unit/level, or the five segments added up."""
    fy = fy or plan.fy
    where = f" · {r.country}" if r.country else ""
    if r.units and r.levels:
        u, lv = r.units[0], r.levels[0]
        return plan.scope_periods(fy, l3=u, mlg=lv, country=r.country), f"{lv} · {u}{where}"
    if r.units:
        u = r.units[0]
        return plan.scope_periods(fy, l3=u, country=r.country), u + where
    if r.levels:
        lv = r.levels[0]
        return plan.scope_periods(fy, mlg=lv, country=r.country), lv + where
    picked = [s for s, on in (("MU", r.mu), ("ATC", r.atc), ("GO", r.go)) if on]
    if len(picked) == 1 or (r.atc or r.go) and r.country:
        key = "MU" if picked == ["MU"] else next(s.key for s in SEGMENTS if s.key.startswith(picked[0]) and (not r.country or s.country == r.country))
        ps = plan.seg_periods(fy, key, r.country)
        if ps is not None:
            return ps, SEGMENT_BY_KEY[key].label + (where if SEGMENT_BY_KEY[key].country is None else "")
    return plan.total_periods(fy, r.country), TOTAL_LABEL + where


def _one(plan: Plan, metric: str, head: dict, cur_l: str, prior_l: str, qtxt: str) -> str:
    """What one row says about the metric: this year against last, and its rate when it has one."""
    name = METRIC_NAME[metric]
    rk = _rate_key(metric)
    if metric == "hc":
        c, p = head["cur"], head["prior"]
        grow = _signed_pct(_chg(c["end"], p["end"])[1]) if p["end"] else ""
        return (
            f"{head['label']}: {_digits(c['beg'])} people at the start of {cur_l}{qtxt} and {_digits(c['end'])} at the end of the plan ({_signed(c['end'] - c['beg'])}); "
            f"{prior_l} ended at {_digits(p['end'])} ({_signed(c['end'] - p['end'])}{', ' + grow if grow else ''})."
        )
    hv, hp = _value(head["cur"], metric), _value(head["prior"], metric)
    d, dp = _chg(hv, hp)
    s = f"{head['label']}: {_digits(hv)} {name}{qtxt} in {cur_l} against {_digits(hp)} in {prior_l} ({_signed(d)}{', ' + _signed_pct(dp) if dp is not None else ''})."
    if rk and head["cur"][rk] is not None:
        s += f" The rate is {_rate(head['cur'][rk])} against {_rate(head['prior'][rk])}."
    return s


def _sentence(plan: Plan, metric: str, rows: list[dict], total: dict | None, listed: bool, r: Read, use_rate: bool, cur_l: str, prior_l: str, qtxt: str, by: str) -> str:
    name = METRIC_NAME[metric]
    rk = _rate_key(metric)
    if listed:  # the named units / levels are what was asked: each one speaks, the total is only context
        s = " ".join(_one(plan, metric, x, cur_l, prior_l, qtxt) for x in rows[:4])
        if len(rows) == 1 and total is not None:
            tv = _value(total["cur"], metric)
            s += f" The whole {total['label']} has {_digits(tv)}{'' if metric == 'hc' else ' ' + name}."
    else:
        s = _one(plan, metric, total or rows[0], cur_l, prior_l, qtxt)
    if len(rows) > 1:
        if use_rate and rk:
            rname = "attrition" if metric == "tot_a" else name
            # a rate over a handful of people says nothing: compare units of at least 50 FTE on average
            big = [x for x in rows if (x["cur"]["beg"] + x["cur"]["end"]) / 2 >= 50] or rows
            note = " (units under 50 FTE are left out of this comparison)" if len(big) < len(rows) else ""
            if r.lo:
                bot = min(big, key=lambda x: x["cur"][rk] if x["cur"][rk] is not None else 1e9)
                s += f" The lowest {rname} rate is {bot['label']} ({_rate(bot['cur'][rk])}){note}."
            else:
                top = max(big, key=lambda x: x["cur"][rk] or 0)
                s += f" The highest {rname} rate is {top['label']} ({_rate(top['cur'][rk])}){note}."
        else:
            val = (lambda x: x["cur"]["end"]) if metric == "hc" else (lambda x: x["cur"][metric])
            top = max(rows, key=val)
            s += f" The largest by {by} is {top['label']} ({_digits(val(top))})."
            if r.lo:
                bot = min(rows, key=val)
                s += f" The smallest is {bot['label']} ({_digits(val(bot))})."
    return s


def _next(metric: str, r: Read) -> list[str]:
    base = [
        "How has headcount evolved by month?",
        "Which unit has the highest attrition rate?",
        "How many joiners are planned by segment?",
        "Where are the involuntary exits by country?",
        "How many promotions are planned?",
    ]
    return base[:4]


def examples() -> list[str]:
    return SUGGESTIONS



# ---- «why»: what explains a change ---------------------------------------------------------------------------------
# the headcount bridge: start + these flows (+ what the export books as other movements) = end
BRIDGE = (
    ("org_j", "Organic joiners", 1),
    ("inorg_j", "Joiners from V&A (inorganic)", 1),
    ("vol_a", "Voluntary exits", -1),
    ("inv_a", "Involuntary exits", -1),
    ("promos", "Promotions in", 1),
    ("promos_out", "Promotions out", -1),
    ("mov_in", "Movements in", 1),
    ("mov_out", "Movements out", -1),
)


def _bridge(m: dict[str, Any]) -> list[tuple[str, float, str]]:
    """(label, value, kind) of a year: start, each flow with its sign, the rest, end. «Other» is what the export books as
    movements, non-regular exits and the like: end minus everything else, never hidden."""
    flows = [(label, sign * m[key], "flow") for key, label, sign in BRIDGE]
    other = (m["end"] - m["beg"]) - sum(v for _, v, _ in flows)
    return [("Start", m["beg"], "stock"), *flows, ("Other movements", other, "flow"), ("End", m["end"], "stock")]


def _why(plan: Plan, r: Read, metric: str, assumptions: list[str], tools: list[dict[str, Any]]) -> dict[str, Any]:
    cur_p, label = _scoped_periods(plan, r, plan.fy)
    prior_p, _ = _scoped_periods(plan, r, plan.prior)
    cur, prior = _fy_from(cur_p), _fy_from(prior_p)
    if not _has_people({"cur": cur, "prior": prior}):
        return _refuse(r.q, "There are no figures for that selection.")
    if metric == "hc":
        return _why_headcount(plan, r, label, cur, prior, assumptions, tools)
    return _why_flow(plan, r, metric, label, cur, prior, assumptions, tools)


def _why_headcount(plan: Plan, r: Read, label: str, cur: dict[str, Any], prior: dict[str, Any], assumptions: list[str], tools: list[dict[str, Any]]) -> dict[str, Any]:
    cur_l, prior_l = fy_label(plan.fy), fy_label(plan.prior)
    b_cur, b_prior = _bridge(cur), _bridge(prior)
    rows = []
    for (name, v, kind), (_, pv, _k) in zip(b_cur, b_prior, strict=True):
        if kind == "flow" and name.startswith("Movements") and not v and not pv:
            continue  # nothing to show
        show = _digits if kind == "stock" else _signed
        rows.append({"label": {"Start": "Start of the year", "End": "End of the year (plan for " + cur_l + ")"}.get(name, name), "values": {cur_l: _fact(v, "FTE", show(v)), prior_l: _fact(pv, "FTE", show(pv))}})
    bridge = {"id": "bridge", "type": "table", "title": f"{label}: from the start to the end of the year", "columns": [cur_l, prior_l], "rows": rows, "rows_total": len(rows)}
    comps = [bridge]
    d = cur["end"] - cur["beg"]
    pct = f" ({num(abs(d) / cur['beg'] * 100)} %)" if cur["beg"] else ""
    flows = [(name, v) for name, v, kind in b_cur if kind == "flow"]
    net_promos = cur["promos"] - cur["promos_out"]
    drivers = [("net promotions in", net_promos, f"{_digits(cur['promos'])} in, {_digits(cur['promos_out'])} out"), ("joiners from V&A", cur["inorg_j"], ""), ("organic joiners", cur["org_j"], ""), ("net movements between units", cur["mov_in"] - cur["mov_out"], f"{_digits(cur['mov_in'])} in, {_digits(cur['mov_out'])} out"), ("exits", -cur["tot_a"], f"{_digits(cur['vol_a'])} voluntary, {_digits(cur['inv_a'])} involuntary")]
    other = flows[-1][1]  # what is left after joiners, exits, promotions and movements
    if abs(other) >= 1:
        drivers.append(("changes the export books as other movements", other, "not joiners, exits or promotions: organisation changes or transfers"))
    drivers = [x for x in drivers if x[1]]
    drivers.sort(key=lambda x: -abs(x[1]))
    say = lambda x: f"{x[0]} {_signed(x[1])}" + (f" ({x[2]})" if x[2] else "")  # noqa: E731
    opening = ""
    if r.up and d < 0:
        opening = "It does not increase: "
    elif r.down and d > 0:
        opening = "It does not fall: "
    verb = "grows" if d > 0 else "falls" if d < 0 else "does not change"
    md = f"{opening}{label} {verb} by {_digits(abs(d))}{pct} between the start of {cur_l} and the end of the plan ({_digits(cur['beg'])} to {_digits(cur['end'])})."
    pro = [x for x in drivers if x[1] > 0]
    con = [x for x in drivers if x[1] < 0]
    if pro:
        md += " What adds: " + "; ".join(say(x) for x in pro[:3]) + "."
    if con:
        md += " What subtracts: " + "; ".join(say(x) for x in con[:2]) + "."
    pd_ = prior["end"] - prior["beg"]
    md += f" In {prior_l} it changed by {_signed(pd_)}."
    # where inside the scope the change comes from
    where = _where_table(plan, r, cur_l)
    if where:
        comps.append(where[0])
        md += " " + where[1] if where[1] else ""
    return result(md=md, understood=f"why headcount changes in {label}, {cur_l}", components=comps, tools=tools, steps=_next("hc", r)) | {"assumptions": assumptions}


def _where_table(plan: Plan, r: Read, cur_l: str) -> tuple[dict[str, Any], str] | None:
    """The same change broken down one step further: a unit by its levels, a level by its units, the MU by its units."""
    items: list[tuple[str, dict[str, Any]]] = []
    if r.units and not r.levels:
        by, title = "level", f"{r.units[0]} by level"
        for lv in sorted([*plan.level_groups(), "NA"], key=_level_rank):
            items.append(("Not applicable" if lv == "NA" else lv, plan.fy_metrics(plan.fy, l3=r.units[0], mlg=lv, country=r.country)))
    elif r.levels and not r.units:
        by, title = "unit", f"{r.levels[0]} by unit"
        for u in plan.units():
            items.append((u, plan.fy_metrics(plan.fy, l3=u, mlg=r.levels[0], country=r.country)))
    elif not (r.units or r.levels or r.atc or r.go or r.country) or r.mu:
        by, title = "unit", "MU (SPP) by unit"
        for u in plan.units():
            items.append((u, plan.fy_metrics(plan.fy, l3=u, country=r.country)))
    else:
        return None
    items = [(n, m) for n, m in items if m["beg"] or m["end"]]
    if len(items) < 2:
        return None
    if by == "unit" or r.up or r.down:
        items.sort(key=lambda x: -(x[1]["end"] - x[1]["beg"]))
    cols = [f"Start {cur_l}", f"End {cur_l} (plan)", "Change"]
    rows = [
        {"label": n, "values": {cols[0]: _fact(m["beg"], "FTE", _digits(m["beg"])), cols[1]: _fact(m["end"], "FTE", _digits(m["end"])), cols[2]: _fact(m["end"] - m["beg"], "FTE", _signed(m["end"] - m["beg"]))}}
        for n, m in items
    ]
    table_ = {"id": "where", "type": "table", "title": title[0].upper() + title[1:] + f", {cur_l}", "columns": cols, "rows": rows, "rows_total": len(rows)}
    top = max(items, key=lambda x: x[1]["end"] - x[1]["beg"])
    low = min(items, key=lambda x: x[1]["end"] - x[1]["beg"])
    up, down = top[1]["end"] - top[1]["beg"], low[1]["end"] - low[1]["beg"]
    bits = []
    if up > 0:
        bits.append(f"the biggest rise is {top[0]} ({_signed(up)})")
    if down < 0:
        bits.append(f"the biggest drop is {low[0]} ({_signed(down)})")
    if not bits:
        return table_, ""
    return table_, f"By {by}, " + " and ".join(bits) + "."


def _why_flow(plan: Plan, r: Read, metric: str, label: str, cur: dict[str, Any], prior: dict[str, Any], assumptions: list[str], tools: list[dict[str, Any]]) -> dict[str, Any]:
    """Why joiners / exits / promotions are what they are: the change against last year and who contributes to it."""
    cur_l, prior_l = fy_label(plan.fy), fy_label(plan.prior)
    name = METRIC_NAME[metric]
    d = cur[metric] - prior[metric]
    if r.units and not r.levels:
        by = "level"
        rows = [(("Not applicable" if lv == "NA" else lv), plan.fy_metrics(plan.fy, l3=r.units[0], mlg=lv, country=r.country), plan.fy_metrics(plan.prior, l3=r.units[0], mlg=lv, country=r.country)) for lv in sorted([*plan.level_groups(), "NA"], key=_level_rank)]
    elif r.levels and not r.units:
        by = "unit"
        rows = [(u, plan.fy_metrics(plan.fy, l3=u, mlg=r.levels[0], country=r.country), plan.fy_metrics(plan.prior, l3=u, mlg=r.levels[0], country=r.country)) for u in plan.units()]
    elif r.mu and not (r.atc or r.go):
        by = "unit"
        rows = [(u, plan.fy_metrics(plan.fy, l3=u, country=r.country), plan.fy_metrics(plan.prior, l3=u, country=r.country)) for u in plan.units()]
    elif r.units and r.levels:
        by, rows = "", []
    else:
        by = "segment"
        rows = [(x["label"], x["cur"], x["prior"]) for x in _segment_rows(plan, r)]
    rows = [(n, c, p) for n, c, p in rows if c[metric] or p[metric]]
    if len(rows) < 2:  # a breakdown of one row explains nothing
        rows = []
    comps = []
    md = f"{label}: {_digits(cur[metric])} {name} in {cur_l} against {_digits(prior[metric])} in {prior_l} ({_signed(d)}"
    md += f", {_signed_pct(_chg(cur[metric], prior[metric])[1])}" if prior[metric] else ""
    md += ")."
    if metric in ("tot_a", "vol_a", "inv_a"):
        dv, di = cur["vol_a"] - prior["vol_a"], cur["inv_a"] - prior["inv_a"]
        md += f" Voluntary exits change by {_signed(dv)} and involuntary exits by {_signed(di)}."
        rk = _rate_key(metric)
        if rk and cur[rk] is not None and prior[rk] is not None:
            md += f" The rate goes from {_rate(prior[rk])} to {_rate(cur[rk])}."
    if rows:
        rows.sort(key=lambda x: -(x[1][metric] - x[2][metric]) * (1 if d >= 0 else -1))
        cols = [cur_l, prior_l, "Change", "Share of the change"]
        out_rows = []
        for n, c, p in rows:
            ch = c[metric] - p[metric]
            share = ch / d * 100 if d else None
            out_rows.append({"label": n, "values": {cols[0]: _fact(c[metric], "people", _digits(c[metric])), cols[1]: _fact(p[metric], "people", _digits(p[metric])), cols[2]: _fact(ch, "people", _signed(ch)), cols[3]: _fact(share, "%", _signed_pct(share))}})
        comps.append({"id": "why", "type": "table", "title": f"{name[0].upper() + name[1:]} by {by}: what explains the change vs {prior_l}", "columns": cols, "rows": out_rows, "rows_total": len(out_rows)})
        lead = [(n, c[metric] - p[metric]) for n, c, p in rows[:2] if (c[metric] - p[metric]) * (1 if d >= 0 else -1) > 0]
        if lead:
            md += f" Most of it comes from {' and '.join(f'{n} ({_signed(v)})' for n, v in lead)}."
    if not comps:
        comps.append(_table("why", f"{name[0].upper() + name[1:]}, {cur_l} against {prior_l}", metric, [{"label": label, "cur": cur, "prior": prior}], None, cur_l, prior_l, False))
    return result(md=md, understood=f"why {name} change in {label}, {cur_l} against {prior_l}", components=comps, tools=tools, steps=_next(metric, r)) | {"assumptions": assumptions}
