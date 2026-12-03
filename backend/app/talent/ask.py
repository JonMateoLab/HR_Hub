"""Ask of Talent Acquisition: a question in English, Spanish or Portuguese answered from the engine (deterministic, no LLM).

A question is read by pieces: WHAT is asked (positions: open, frozen, canceled, filled, overdue; candidates: in process, rejected,
declined, offers, offer rejected, committed accept, joiners), ABOUT WHAT (an Org Unit L3, a country, a skill, a management level)
and HOW it is cut (by unit, skill, level, city, source, rejection reason, stage, start month, or month by month). Names come from
the data; the keywords of the three languages sit side by side. Answers are always in English, in the shape of every Ask
(``kit.result``), so the portal renders them with the same page.
"""

from __future__ import annotations

import re
from typing import Any

from app.cargable.fmt import num, pct
from app.cargable.kit import fact, result
from app.hr_semantic import load
from app.supply.ask import _MONTHS, COUNTRIES, _find, _plain
from app.talent.engine import Talent
from app.talent.source import month_label

_CAT = load("talent-acquisition")  # keywords and names: config/hr_semantic/talent-acquisition/vocabulary.yaml

SUGGESTIONS = [
    "How many positions are open?",
    "How many joiners do we have and where do they come from?",
    "Which unit has the most open positions?",
]

P_OPEN = re.compile(_CAT.pattern("open"))
P_FROZEN = re.compile(_CAT.pattern("frozen"))
P_CANCEL = re.compile(_CAT.pattern("cancel"))
P_FILLED = re.compile(_CAT.pattern("filled"))
P_OVERDUE = re.compile(_CAT.pattern("overdue"))
P_JOIN = re.compile(_CAT.pattern("join"))
P_COMMIT = re.compile(_CAT.pattern("commit"))
P_INPROC = re.compile(_CAT.pattern("inproc"))
P_REJECT = re.compile(_CAT.pattern("reject"))
P_DECLINE = re.compile(_CAT.pattern("decline"))
P_OFFER = re.compile(_CAT.pattern("offer"))
P_OFFER_REJ = re.compile(_CAT.pattern("offer_rej"))
P_CAND = re.compile(_CAT.pattern("cand"))
P_BY_UNIT = re.compile(_CAT.pattern("by_unit"))
P_BY_SKILL = re.compile(_CAT.pattern("by_skill"))
P_BY_LEVEL = re.compile(_CAT.pattern("by_level"))
P_BY_CITY = re.compile(_CAT.pattern("by_city"))
P_BY_SOURCE = re.compile(_CAT.pattern("by_source"))
P_BY_REASON = re.compile(_CAT.pattern("by_reason"))
P_BY_STAGE = re.compile(_CAT.pattern("by_stage"))
P_BY_MONTH = re.compile(_CAT.pattern("by_month"))
P_EVOL = re.compile(_CAT.pattern("evol"))
P_AGE = re.compile(_CAT.pattern("age"))
P_HOW = re.compile(_CAT.pattern("how"))
P_RANK_HI = re.compile(_CAT.pattern("rank_hi"))
P_RANK_LO = re.compile(_CAT.pattern("rank_lo"))
P_PCT = re.compile(_CAT.pattern("pct"))

POS_METRICS = dict(_CAT.vocabulary["pos_metrics"])
CAND_METRICS = dict(_CAT.vocabulary["cand_metrics"])
DIM_COL = dict(_CAT.vocabulary["dim_col"])
DIM_NAME = dict(_CAT.vocabulary["dim_name"])
_STOP_CAPS = set(_CAT.vocabulary["stop_caps"])


def _n(x: float | int | None) -> str:
    return "—" if x is None else num(float(x), 0)


def _ratio(a: float, b: float) -> float | None:
    return a / b if b else None


class Read:
    """What a question asks for."""

    def __init__(self, eng: Talent, question: str, month: str | None):
        self.q = question
        opts = eng.options(month)
        self.units_all: list[str] = opts["units"]
        self.skills_all: list[str] = opts["skills"]
        self.l1_all: list[str] = opts["l1"]
        self.l2_all: list[str] = opts["l2"]
        m = eng.frames[eng._pick(month)]  # noqa: SLF001 - same package
        levels = [str(x) for x in m["level"].dropna().unique()]
        t = _plain(question)
        from app.cargable import views

        self.hidden_hit = [h for h in sorted(views.hidden_units()) if re.search(r"(?<![a-z0-9])" + re.escape(_plain(h)).replace(r"\ ", r"\s+") + r"(?![a-z0-9])", t)]
        unit_alias = {}
        for u in self.units_all:
            p = _plain(u)
            unit_alias[p] = u
            short = re.sub(r" and \w+$", "", p)
            if short != p and len(short) >= 6:
                unit_alias.setdefault(short, u)
        # Org Unit L1 / L2 first (never «SPP»: «SPP Iberia» is the whole portal, not a filter), then the L3 units in what is left
        self.l1s, rest = _find(t, {_plain(u): u for u in opts["l1"]})
        self.l2s, rest = _find(rest, {_plain(u): u for u in opts["l2"] if _plain(u) != "spp"})
        self.units, rest = _find(rest, unit_alias)
        lvl_alias: dict[str, str] = {}
        for lv in levels:
            name = _plain(re.sub(r"^\d+-", "", lv))
            lvl_alias[name] = lv
            lvl_alias[name + "s"] = lv
        for word, suffix in (("consultant", "Consultant"), ("consultants", "Consultant"), ("consultor", "Consultant"), ("consultores", "Consultant"), ("analista", "-Analyst"), ("analistas", "-Analyst")):
            hit = next((lv for lv in levels if suffix in lv and (suffix != "Consultant" or "Team Lead" in lv or lv.endswith("Consultant"))), None)
            if hit:
                lvl_alias.setdefault(word, hit)
        lvl_alias = {k: v for k, v in lvl_alias.items() if v}
        self.levels, rest = _find(rest, lvl_alias)
        self.skills, rest = _find(rest, {_plain(s): s for s in self.skills_all if len(_plain(s)) >= 2})
        self.country = next((v for k, v in COUNTRIES.items() if re.search(rf"\b{k}\b", rest)), None)
        self.rest = rest
        self.month: str | None = None
        self.month_seen = False
        mm = re.search(r"\b(" + "|".join(sorted(_MONTHS, key=len, reverse=True)) + r")\b(?:\s+(?:de\s+)?(20\d\d|\d\d))?", rest)
        if mm and (mm.group(1) != "may" or mm.group(2) or re.search(r"\b(?:in|en|de|em|of)\s+may\b", rest)):
            self.month_seen = True
            mon = _MONTHS[mm.group(1)]
            year = (int(mm.group(2)) if len(mm.group(2)) == 4 else 2000 + int(mm.group(2))) if mm.group(2) else None
            cands = [x for x in eng.months() if int(x[5:]) == mon and (year is None or int(x[:4]) == year)]
            self.month = cands[-1] if cands else None
            self.month_asked = f"{mm.group(1).capitalize()}{' ' + mm.group(2) if mm.group(2) else ''}"
        self.pct = bool(P_PCT.search(rest))
        self.hi = bool(P_RANK_HI.search(rest))
        self.lo = bool(P_RANK_LO.search(rest))
        self.how = bool(P_HOW.search(rest))
        self.evol = bool(P_EVOL.search(rest))
        self.age = bool(P_AGE.search(rest))
        # which figure: a position one or a candidate one
        self.pos_metric = (
            "overdue" if P_OVERDUE.search(rest)
            else "frozen" if P_FROZEN.search(rest)
            else "canceled" if P_CANCEL.search(rest)
            else "filled" if P_FILLED.search(rest)
            else "open" if P_OPEN.search(rest)
            else None
        )
        self.cand_metric = (
            "offer_rejected" if P_OFFER_REJ.search(rest)
            else "committed" if P_COMMIT.search(rest)
            else "joiners" if P_JOIN.search(rest)
            else "in_process" if P_INPROC.search(rest)
            else "rejected" if P_REJECT.search(rest)
            else "declined" if P_DECLINE.search(rest)
            else "offers" if P_OFFER.search(rest)
            else None
        )
        cand_words = bool(P_CAND.search(rest))
        self.domain = "pipeline" if (self.cand_metric or cand_words) and not (self.pos_metric in ("open", "frozen", "canceled", "overdue") and not cand_words) else "positions"
        if self.cand_metric == "joiners" and self.pos_metric == "filled":
            self.domain = "pipeline"
        self.group: str | None = None
        for name, pat in (("source", P_BY_SOURCE), ("reason", P_BY_REASON), ("stage", P_BY_STAGE), ("month", P_BY_MONTH), ("unit", P_BY_UNIT), ("skill", P_BY_SKILL), ("level", P_BY_LEVEL), ("city", P_BY_CITY)):
            if pat.search(rest):
                self.group = name
                break
        if self.group == "reason" and not self.cand_metric:
            self.cand_metric = "offer_rejected"
            self.domain = "pipeline"
        if self.group in ("source", "stage"):
            self.domain = "pipeline"
        self.unknown = self._unknown(question)

    def _unknown(self, question: str) -> list[str]:
        known: set[str] = set(_STOP_CAPS)
        for n in [*self.units_all, *self.skills_all, *self.l1_all, *self.l2_all, *COUNTRIES, "Madrid", "Lisbon", "Barcelona", "Malaga", "Braga", "Sevilla", "Bilbao", "Valencia", "Coimbra", "Porto"]:
            known.update(_plain(n).split())
        for lv in ("Analyst", "Manager", "Consultant", "Associate", "Senior", "Director", "Lead", "Team"):
            known.add(lv.lower())
        out = []
        for i, w in enumerate(re.findall(r"[A-Za-zÀ-ÿ][\w&'\-]*", question)):
            if i == 0 or not w[0].isupper() or w.isupper() or len(w) <= 3 or re.fullmatch(r"(?:FY|Q)\d+", w):
                continue
            p = _plain(w)
            if p in known or p.rstrip("s") in known or p in _MONTHS:
                continue
            out.append(w)
        return out


# ------------------------------------------------------------------------------------------------------ formatting
def _refuse(question: str, why: str) -> dict[str, Any]:
    return result(md=why, understood=question.strip().rstrip("?"), components=[], tools=[], steps=SUGGESTIONS, outcome="unsupported")


def _pos_vals(r: dict[str, Any]) -> dict[str, Any]:
    return {
        "Open": fact(r["open"], "positions", _n(r["open"])),
        "Frozen": fact(r["frozen"], "positions", _n(r["frozen"])),
        "Canceled": fact(r["canceled"], "positions", _n(r["canceled"])),
        "Filled": fact(r["filled"], "positions", _n(r["filled"])),
        "Total": fact(r["total"], "positions", _n(r["total"])),
        "% filled": fact(r["filled_pct"], "%", pct(r["filled_pct"])),
    }


def _cand_vals(r: dict[str, Any]) -> dict[str, Any]:
    return {
        "In process": fact(r["in_process"], "candidates", _n(r["in_process"])),
        "Rejected": fact(r["rejected"], "candidates", _n(r["rejected"])),
        "Declined": fact(r["declined"], "candidates", _n(r["declined"])),
        "Offer rejected": fact(r["offer_rejected"], "candidates", _n(r["offer_rejected"])),
        "Committed accept": fact(r["committed"], "candidates", _n(r["committed"])),
        "Joiners": fact(r["joiners"], "candidates", _n(r["joiners"])),
    }


def _table(cid: str, title: str, cols: list[str], rows: list[dict[str, Any]], vals, total: dict[str, Any] | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {"id": cid, "type": "table", "title": title, "columns": cols, "rows": [{"label": r["label"], "values": vals(r)} for r in rows], "rows_total": len(rows)}
    if total:
        out["total"] = vals(total)
    return out


def _count_table(cid: str, title: str, rows: list[dict[str, Any]], head: str) -> dict[str, Any]:
    return {
        "id": cid,
        "type": "table",
        "title": title,
        "columns": ["Number", "% of total"],
        "rows": [{"label": r["label"], "values": {"Number": fact(r["n"], "n", _n(r["n"])), "% of total": fact(r["pct"], "%", pct(r["pct"]))}} for r in rows],
        "rows_total": len(rows),
    }


def _next(domain: str) -> list[str]:
    if domain == "pipeline":
        return ["How many joiners do we have and where do they come from?", "Why are offers rejected?", "Candidates by Org Unit L3"]
    return ["Open positions by Org Unit L3", "How many open positions are overdue?", "When will the filled positions start?"]


# --------------------------------------------------------------------------------------------------------- the answer
def answer(question: str, eng: Talent, month: str | None = None) -> dict[str, Any]:
    if not eng.months():
        return _refuse(question, "There is no Recruiting file loaded yet.")
    r = Read(eng, question, month)
    if r.hidden_hit:
        return _refuse(question, f"Figures for {' and '.join(r.hidden_hit)} are not shown in this portal.")
    if r.unknown:
        names = ", ".join(f"«{n}»" for n in r.unknown)
        return _refuse(question, f"I did not find {names} among the Org Units (L1, L2, L3), skills, countries or levels of the file. Names below Org Unit L3 are not available here. The units are: {', '.join(r.units_all)}.")
    if r.month_seen and r.month is None:
        return _refuse(question, f"There is no file for {r.month_asked}. The months I have are: {', '.join(month_label(m) for m in eng.months())}.")
    understood_any = r.l1s or r.l2s or r.pos_metric or r.cand_metric or r.group or r.evol or r.age or r.how or r.units or r.skills or r.country or r.levels
    if not understood_any and not re.search(r"position|requisition|candidate|joiner|recruit|hiring|vacan|vagas|plaza|contrata", r.rest):
        return _refuse(question, "I did not understand that. I can answer about positions (open, frozen, canceled, filled, overdue) and about the candidate pipeline (in process, rejected, declined, offers, committed accepts, joiners), by Org Unit L3, skill, level, city, source or month.")
    if len(r.units) > 1:
        return _compare(question, eng, r, r.month or month)
    l3 = r.units[0] if r.units else None
    skill = r.skills[0] if r.skills else None
    country = r.country
    use = r.month or month
    try:
        v = eng.recruiting_view(use, country, l3, skill, r.levels[0] if r.levels and r.group != "level" else None, r.l1s[0] if r.l1s else None, r.l2s[0] if r.l2s else None)
    except LookupError as e:
        return _refuse(question, f"{e}. The months I have are: {', '.join(month_label(m) for m in eng.months())}.")
    label = v["label"]
    assumptions = [f"Figures are those of the {v['month_label']} file (report date {v['as_of']})."] if not r.month else []
    if use and v["month"] != use and not r.month:
        assumptions = [f"There is no file for {month_label(use)}; the latest before it is {v['month_label']}."]
    tools = [{"tool": "talent.engine", "args": {"month": v["month"], "l3": l3, "skill": skill, "country": country}}]
    k, p = v["kpi"], v["pipeline"]["kpi"]
    dom = r.domain

    def done(md: str, comps: list[dict[str, Any]], what: str, d: str = dom) -> dict[str, Any]:
        return result(md=md, understood=f"{what}, {label}", components=comps, tools=tools, steps=_next(d)) | {"assumptions": assumptions}

    # evolution across the monthly files
    if r.evol:
        rows = v["trend"]
        comp = {
            "id": "trend",
            "type": "table",
            "title": f"{label}: by monthly file",
            "columns": ["Open", "Frozen", "Filled", "Joiners", "In process"],
            "rows": [{"label": t["label"], "values": {c: fact(t[key], "n", _n(t[key])) for c, key in (("Open", "open"), ("Frozen", "frozen"), ("Filled", "filled"), ("Joiners", "joiners"), ("In process", "in_process"))}} for t in rows],
            "rows_total": len(rows),
        }
        if len(rows) > 1:
            a, b = rows[0], rows[-1]
            md = f"{label}: open positions go from {_n(a['open'])} in {a['label']} to {_n(b['open'])} in {b['label']}; filled from {_n(a['filled'])} to {_n(b['filled'])}."
        else:
            md = f"{label}: only one file so far ({rows[0]['label']}): {_n(rows[0]['open'])} open positions and {_n(rows[0]['filled'])} filled. The trend grows with each monthly file."
        return done(md, [comp], "evolution by monthly file")

    # when the filled positions start
    if r.group == "month":
        pts = v["filled_by_month"]
        comp = {
            "id": "filled-by-month",
            "type": "table",
            "title": f"{label}: filled positions by start month",
            "columns": ["Joiners", "Committed accept", "Total", "% of total"],
            "rows": [{"label": q["label"], "values": {"Joiners": fact(q["joiners"], "n", _n(q["joiners"])), "Committed accept": fact(q["committed"], "n", _n(q["committed"])), "Total": fact(q["total"], "n", _n(q["total"])), "% of total": fact(q["pct"], "%", pct(q["pct"]))}} for q in pts],
            "rows_total": len(pts),
        }
        if not pts:
            return _refuse(question, "There are no joiners or committed accepts with a start date for that selection.")
        nxt = [q for q in pts if q["committed"]]
        md = f"{label}: {_n(sum(q['total'] for q in pts))} filled positions by start month; {_n(sum(q['committed'] for q in pts))} are committed accepts still to start" + (f", mostly in {max(nxt, key=lambda q: q['committed'])['label']}." if nxt else ".")
        return done(md, [comp], "filled positions by start month", "positions")

    if r.age:
        comps = [_count_table("ageing", f"{label}: open requisitions by age (days since status date)", v["ageing"], ""), _count_table("overdue-ageing", f"{label}: overdue open positions (days since target start)", v["overdue_ageing"], "")]
        old = sum(x["n"] for x in v["ageing"] if x["old"])
        tot = sum(x["n"] for x in v["ageing"])
        return done(f"{label}: {_n(old)} of {_n(tot)} open requisitions ({pct(_ratio(old, tot))}) are more than 90 days old; {_n(k['open_overdue'])} open positions are past their start date.", comps, "ageing of open demand", "positions")

    # pipeline lists
    if r.group in ("source", "reason", "stage"):
        src = {"source": ("sources", "Joiners by source", "joiners"), "reason": ("reasons", "Offer rejection reasons", "rejected offers"), "stage": ("stages", "Candidates in process by stage", "candidates in process")}[r.group]
        rows = v["pipeline"][src[0]]
        if not rows:
            return _refuse(question, f"There are no {src[2]} for that selection.")
        top = rows[0]
        md = f"{label}: {src[1].lower()}: the largest is {top['label']} with {_n(top['n'])} ({pct(top['pct'])}). " + ("Then " + ", ".join(f"{x['label']} ({_n(x['n'])})" for x in rows[1:4]) + "." if len(rows) > 1 else "")
        return done(md, [_count_table(src[0], f"{label}: {src[1]}", rows, "")], src[1].lower(), "pipeline")

    # a breakdown by unit / skill / level / city
    if r.group in DIM_COL or ((r.hi or r.lo) and not (r.pos_metric is None and r.cand_metric is None and False)):
        grp = r.group or "unit"
        col = DIM_COL[grp]
        if dom == "pipeline" and col in ("l3", "level"):
            t = next(x for x in v["cand_tables"] if x["title"] == ("Org Unit L3" if col == "l3" else "Management level"))
            key = r.cand_metric if r.cand_metric in ("in_process", "rejected", "declined", "offer_rejected", "committed", "joiners") else "in_process"
            rows = t["rows"] + ([t["remaining"]] if t["remaining"] else [])
            ranked = sorted([x for x in t["rows"]], key=lambda x: (x[key] if not r.lo else -x[key]), reverse=True)
            comp = _table("cand-cut", f"{label}: candidates by {DIM_NAME[grp]}", ["In process", "Rejected", "Declined", "Offer rejected", "Committed accept", "Joiners"], rows, _cand_vals, t["total"])
            top = ranked[0]
            md = f"By {DIM_NAME[grp]}, the {'lowest' if r.lo else 'highest'} number of {CAND_METRICS[key]} is {top['label']}: {_n(top[key])}. " + ("Then " + ", ".join(f"{x['label']} ({_n(x[key])})" for x in ranked[1:4]) + "." if len(ranked) > 1 else "")
            return done(md, [comp], f"{CAND_METRICS[key]} by {DIM_NAME[grp]}", "pipeline")
        t = next(x for x in v["dims"] if x["title"] == {"l3": "Org Unit L3", "skill": "Skill", "level": "Management level", "city": "City"}[col])
        key = {"open": "open", "frozen": "frozen", "canceled": "canceled", "filled": "filled", "overdue": "open"}.get(r.pos_metric or "open", "open")
        if r.pct:
            key = "filled_pct"
        rows = t["rows"] + ([t["remaining"]] if t["remaining"] else [])
        ranked = sorted(t["rows"], key=lambda x: ((x[key] or 0) if not r.lo else -(x[key] or 0)), reverse=True)
        comp = _table("pos-cut", f"{label}: positions by {DIM_NAME[grp]}", ["Open", "Frozen", "Canceled", "Filled", "Total", "% filled"], rows, _pos_vals, t["total"])
        top = ranked[0]
        shown = (lambda x: pct(x[key])) if key == "filled_pct" else (lambda x: _n(x[key]))
        what = "share filled" if key == "filled_pct" else POS_METRICS.get(key, key)
        md = f"By {DIM_NAME[grp]}, the {'lowest' if r.lo else 'highest'} {what} is {top['label']}: {shown(top)}. " + ("Then " + ", ".join(f"{x['label']} ({shown(x)})" for x in ranked[1:4]) + "." if len(ranked) > 1 else "")
        if t["hidden_inside"]:
            md += " Units the portal does not show are inside the total."
        return done(md, [comp], f"{what} by {DIM_NAME[grp]}", "positions")

    # headlines
    comps: list[dict[str, Any]] = []
    if dom == "pipeline":
        met = r.cand_metric
        if met and not r.how:
            val = p[met]
            base = p["offers"] if met in ("committed", "joiners", "offer_rejected") else p["total"]
            of = "offers" if met in ("committed", "joiners", "offer_rejected") else "candidates"
            md = f"{label}: {_n(val)} {CAND_METRICS[met]} ({pct(_ratio(val, base))} of the {_n(base)} {of})."
        else:
            md = (
                f"{label}: {_n(p['total'])} candidates: {_n(p['in_process'])} in process ({pct(p['in_process_pct'])}), {_n(p['rejected'])} rejected and {_n(p['declined'])} declined. "
                f"{_n(p['offers'])} offers were extended: {_n(p['joiners'])} joiners, {_n(p['committed'])} committed accepts and {_n(p['offer_rejected'])} rejected ({pct(p['offer_rejected_pct'])})."
            )
        comps.append(_table("pipeline", f"{label}: candidates", ["In process", "Rejected", "Declined", "Offer rejected", "Committed accept", "Joiners"], [{"label": label, "in_process": p["in_process"], "rejected": p["rejected"], "declined": p["declined"], "offer_rejected": p["offer_rejected"], "committed": p["committed"], "joiners": p["joiners"]}], _cand_vals))
        return done(md, comps, "candidate pipeline")
    met = r.pos_metric
    if met and not r.how:
        val = k["open_overdue"] if met == "overdue" else k[met]
        extra = {
            "open": f" ({_n(k['open_reqs'])} requisitions); {_n(k['open_overdue'])} are past their start date ({pct(k['open_overdue_pct'])}).",
            "overdue": f", {pct(k['open_overdue_pct'])} of the {_n(k['open'])} open positions.",
            "frozen": f"; {_n(k['frozen_overdue'])} are overdue ({pct(k['frozen_overdue_pct'])}).",
            "canceled": f", {pct(k['canceled_pct'])} of all positions.",
            "filled": f" ({_n(k['joiners'])} joiners and {_n(k['committed'])} committed accepts), {pct(k['filled_pct'])} of open plus filled.",
        }[met]
        md = f"{label}: {_n(val)} {POS_METRICS[met]}{extra}"
    else:
        md = (
            f"{label}: {_n(k['open'])} open positions ({_n(k['open_overdue'])} overdue, {pct(k['open_overdue_pct'])}), {_n(k['frozen'])} frozen, {_n(k['canceled'])} canceled and {_n(k['filled'])} filled "
            f"({pct(k['filled_pct'])}: {_n(k['joiners'])} joiners, {_n(k['committed'])} committed accepts). {_n(p['in_process'])} candidates are in process."
        )
    comps.append(_table("positions", f"{label}: positions", ["Open", "Frozen", "Canceled", "Filled", "Total", "% filled"], [{"label": label, "open": k["open"], "frozen": k["frozen"], "canceled": k["canceled"], "filled": k["filled"], "total": k["total_positions"], "filled_pct": k["filled_pct"]}], _pos_vals))
    return done(md, comps, "managed demand")


def _compare(question: str, eng: Talent, r: Read, month: str | None) -> dict[str, Any]:
    rows, cand = [], []
    for u in r.units:
        try:
            v = eng.recruiting_view(month, r.country, u, r.skills[0] if r.skills else None, r.levels[0] if r.levels else None, r.l1s[0] if r.l1s else None, r.l2s[0] if r.l2s else None)
        except LookupError as e:
            return _refuse(question, str(e))
        k, p = v["kpi"], v["pipeline"]["kpi"]
        rows.append({"label": u, "open": k["open"], "frozen": k["frozen"], "canceled": k["canceled"], "filled": k["filled"], "total": k["total_positions"], "filled_pct": k["filled_pct"]})
        cand.append({"label": u, **{x: p[x] for x in ("in_process", "rejected", "declined", "offer_rejected", "committed", "joiners")}})
    comps = [_table("compare-pos", "Positions, side by side", ["Open", "Frozen", "Canceled", "Filled", "Total", "% filled"], rows, _pos_vals), _table("compare-cand", "Candidates, side by side", ["In process", "Rejected", "Declined", "Offer rejected", "Committed accept", "Joiners"], cand, _cand_vals)]
    best = max(rows, key=lambda x: x["open"])
    md = " · ".join(f"{x['label']}: {_n(x['open'])} open, {_n(x['filled'])} filled ({pct(x['filled_pct'])})" for x in rows) + f". The most open positions are in {best['label']}."
    return result(md=md, understood="comparison, " + " vs ".join(r.units), components=comps, tools=[{"tool": "talent.engine", "args": {"month": month}}], steps=_next("positions"))
