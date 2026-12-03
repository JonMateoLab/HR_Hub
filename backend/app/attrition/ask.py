"""Ask of Attrition: a question in English, Spanish or Portuguese answered from the engine (deterministic, no LLM).

A question is read by pieces: WHAT is asked (attrition rate or number of separations; voluntary, involuntary or total; the headcount
and its growth), OVER WHAT window (last month, last 3 months, last 12 months), ABOUT WHAT (an Org Unit, a country, a level group) and
HOW it is cut (by unit, level, country, month by month, highest / lowest). Keywords live in the semantic layer
(``config/hr_semantic/attrition/vocabulary.yaml``). Answers are always in English, in the shape of every Ask (``kit.result``).
"""

from __future__ import annotations

import re
from typing import Any

from app.attrition.engine import ROOT, Attrition
from app.cargable.fmt import num, pct
from app.cargable.kit import fact, result
from app.hr_semantic import load
from app.supply.ask import _LEVEL_ALIASES, _MONTHS, _find, _plain

_CAT = load("attrition")
P = {k: re.compile(v) for k, v in _CAT.vocabulary["patterns"].items()}
WINDOW_PATS = [(w, re.compile(p)) for w, p in _CAT.vocabulary["windows"].items()]
STOP = set(_CAT.vocabulary["stop_caps"])
KIND_NAME = {"voluntary": "voluntary attrition", "involuntary": "involuntary attrition", "total": "attrition"}
WINDOW_NAME = {
    "1m": "the last month (annualised)",
    "3m": "the last 3 months (annualised)",
    "12m": "the last 12 months",
}
MIN_BASE = 50  # a rate is compared between units only from this average headcount (like HC Plan's 50 FTE)
COLS = ["Headcount", "Voluntary", "Involuntary", "Total", "Separations"]

SUGGESTIONS = [
    "How is attrition doing?",
    "Which unit has the highest attrition?",
    "What is the headcount and its growth?",
    "Attrition by level",
]


def _n(x: float | None) -> str:
    return "—" if x is None else num(x, 0)


def _refuse(question: str, why: str) -> dict[str, Any]:
    return result(
        md=why,
        understood=f"“{question}” could not be answered",
        components=[],
        tools=[],
        steps=SUGGESTIONS[:3],
        outcome="clarify",
    )


def _vals(r: dict[str, Any], w: str) -> dict[str, Any]:
    return {
        "Headcount": fact(r.get("hc_end"), "FTE", _n(r.get("hc_end"))),
        "Voluntary": fact(r["voluntary_" + w]["rate"], "%", pct(r["voluntary_" + w]["rate"])),
        "Involuntary": fact(r["involuntary_" + w]["rate"], "%", pct(r["involuntary_" + w]["rate"])),
        "Total": fact(r["total_" + w]["rate"], "%", pct(r["total_" + w]["rate"])),
        "Separations": fact(r["total_" + w]["n"], "n", _n(r["total_" + w]["n"])),
    }


def _table(cid: str, title: str, rows: list[dict[str, Any]], w: str) -> dict[str, Any]:
    return {
        "id": cid,
        "type": "table",
        "title": title,
        "columns": COLS,
        "rows": [{"label": r["label"], "values": _vals(r, w)} for r in rows],
        "rows_total": len(rows),
    }


class Read:
    """The pieces of one question."""

    def __init__(self, eng: Attrition, question: str):
        from app.cargable import views

        t = _plain(question)
        self.hidden_hit = [
            h
            for h in sorted(views.hidden_units())
            if re.search(r"(?<![a-z0-9])" + re.escape(_plain(h)).replace(r"\ ", r"\s+") + r"(?![a-z0-9])", t)
        ]
        self.where = (
            eng.units()
        )  # unit name -> the paths where it sits (a name can sit under several parents)
        self.all_names = [*self.where, *eng.countries]
        aliases = {_plain(n): n for n in self.all_names}
        for n in list(aliases.values()):
            short = re.sub(r" and \w+$", "", _plain(n))
            if len(short) >= 6:
                aliases.setdefault(short, n)
        found, rest = _find(t, aliases)
        self.countries = [n for n in found if n in eng.countries]
        self.units = [n for n in found if n not in eng.countries]
        self.pick: dict[str, tuple[str, ...]] = {}
        self.assumed: list[str] = []
        self.ambiguous = []
        for n in self.units:
            paths = self.where[n]
            under_root = [x for x in paths if x[0] == ROOT]
            if len(paths) == 1:
                self.pick[n] = paths[0]
            elif (
                len(under_root) == 1
            ):  # the portal is about SPP: a name that is also elsewhere means the SPP one
                self.pick[n] = under_root[0]
                self.assumed.append(
                    f"«{n}» taken as {' › '.join(under_root[0])} (the name also exists elsewhere)."
                )
            else:
                self.ambiguous.append((n, paths))
        self.levels, rest = _find(rest, {k: v for k, v in _LEVEL_ALIASES.items()})
        self.rest = rest
        known = {w for n in [*self.all_names, *_LEVEL_ALIASES, *_MONTHS] for w in _plain(n).split()} | STOP
        caps = [m.group() for m in re.finditer(r"\b[A-Z][A-Za-z&]{2,}\b", question) if m.start() > 0]
        self.unknown = [
            c
            for c in caps
            if _plain(c) not in known and not any(_plain(c) in _plain(n) for n in self.all_names)
        ]
        has = lambda k: bool(P[k].search(rest))  # noqa: E731
        vol, inv = has("voluntary"), has("involuntary")
        self.kind = "voluntary" if vol and not inv else "involuntary" if inv and not vol else "total"
        self.kind_named = vol or inv
        self.window = next((w for w, p in WINDOW_PATS if p.search(rest)), "12m")
        self.window_named = any(p.search(rest) for _, p in WINDOW_PATS)
        self.count = has("count") and not has("rate")
        self.attr = has("attrition") or self.kind_named or has("rate")
        self.hc = (has("headcount") or has("growth")) and not self.attr
        self.evol = has("evolution")
        self.group = (
            "unit"
            if has("by_unit")
            else "level"
            if has("by_level")
            else "country"
            if has("by_country")
            else None
        )
        self.hi, self.lo = has("rank_hi"), has("rank_lo")
        self.how = has("how")
        self.compare = has("compare")


def _next(domain: str) -> list[str]:
    if domain == "hc":
        return ["How is attrition doing?", "Which unit has the highest attrition?", "Attrition by level"]
    return [
        "Voluntary attrition by unit",
        "Attrition by level",
        "What is the headcount and how has it grown?",
    ]


def answer(question: str, eng: Attrition) -> dict[str, Any]:
    r = Read(eng, question)
    if r.hidden_hit:
        return _refuse(question, f"Figures for {' and '.join(r.hidden_hit)} are not shown in this portal.")
    if r.unknown:
        names = ", ".join(f"«{n}»" for n in r.unknown)
        return _refuse(
            question,
            f"I did not find {names} among the Org Units (2 to 5), countries or levels of the file. The Org Unit 2 and 3 names are: {', '.join(sorted({p[-1] for ps in r.where.values() for p in ps if len(p) <= 2}))}.",
        )
    if r.evol:
        return _refuse(
            question,
            "There is no history to show: the portal holds a single HC & Attrition file (its period is the last 12 months). Ask for the figure itself, or by unit, level or country.",
        )
    if r.ambiguous:
        n, paths = r.ambiguous[0]
        return _refuse(
            question,
            f"«{n}» is in more than one place: {'; '.join(' › '.join(x) for x in paths[:6])}. Name the unit above it (for example «{n} in {paths[0][0]}»), or filter the Overview page.",
        )
    if not (
        r.attr or r.hc or r.evol or r.group or r.how or r.units or r.countries or r.levels or r.hi or r.lo
    ):
        return _refuse(
            question,
            "I did not understand that. I can answer about attrition (voluntary, involuntary, total; last month, 3 months or 12 months), the headcount and its growth, by unit, level group, country or month.",
        )
    if len(r.units) + len(r.countries) > 1 and not (len(r.units) == 1 and len(r.countries) == 1):
        return _compare(question, eng, r)
    country = r.countries[0] if r.countries else None
    path = r.pick[r.units[0]] if r.units else ()
    assumptions = list(r.assumed)
    level = r.levels[0] if r.levels else None
    group = r.group or ("unit" if (r.hi or r.lo) and not r.units and not r.levels else None)
    if group == "unit" and not path and ROOT in eng.units():
        path = (ROOT,)  # «by unit» with nothing named: the units of SPP
        assumptions.append(f"Units of {ROOT} (name an Org Unit 2 or 3 to open another).")
    try:
        v = eng.attrition_view(country, *path, *([None] * (4 - len(path))), level)
    except LookupError as e:
        return _refuse(question, f"{e}.")
    label, w = v["label"], r.window
    tools = [{"tool": "attrition.engine", "args": {"country": country, "path": list(path), "level": level}}]
    assumptions.append(f"Figures are those of the {v['month_label']} file.")
    if v["kpi"].get("estimated"):
        assumptions.append(
            "Rates by level group are estimates: the file gives average headcount per unit, not per level (counts are exact)."
        )
    if not r.window_named and r.attr:
        assumptions.append("No period named: the last 12 months.")

    def done(md: str, comps: list[dict[str, Any]], what: str, dom: str = "attr") -> dict[str, Any]:
        return result(
            md=md, understood=f"{what}, {label}", components=comps, tools=tools, steps=_next(dom)
        ) | {"assumptions": assumptions}

    kn, wn = KIND_NAME[r.kind], WINDOW_NAME[w]
    k = v["kpi"]
    key = f"{r.kind}_{w}"

    # a breakdown, or who is highest / lowest
    if group:
        if group == "level":
            rows, title = [x for x in v["levels"] if x["label"] != "Total"], "By level group"
        elif group == "country":
            rows, title = v["tables"]["country"]["rows"], "By country"
        else:
            rows, title = v["tables"]["children"]["rows"], f"By {v['tables']['children']['title'] or 'unit'}"
        rows = [x for x in rows if x[key]["rate"] is not None]
        small = [x["label"] for x in rows if (x.get(f"avg_hc_{w}") or 0) < MIN_BASE] if not r.count else []
        rows = [x for x in rows if x["label"] not in small]  # a rate on a handful of people is not compared
        if not rows:
            return _refuse(question, f"There is no breakdown by {group} for {label}.")
        sort_key = (lambda x: x[key]["n"]) if r.count else (lambda x: x[key]["rate"])
        ordered = sorted(rows, key=sort_key, reverse=not r.lo)
        top = ordered[0]
        what = f"{top[key]['n']:.0f} separations" if r.count else pct(top[key]["rate"])
        md = f"{'Lowest' if r.lo else 'Highest'} {kn} over {wn}: **{top['label']}** with {what}."
        if small:
            md += f" Not compared (fewer than {MIN_BASE} people on average): {', '.join(small)}."
        return done(md, [_table("by", f"{title}: {kn} ({w.upper()})", ordered, w)], f"{kn} by {group}")

    # the headcount
    if r.hc:
        rows = [x for x in v["levels"] if x["label"] != "Total"] if not level else []
        md = f"{label} has **{_n(k['hc_end'])}** people at the end of {v['month_label']}, against {_n(k['hc_begin'])} at the start of the fiscal year ({_n(k['year_growth'])} in the year"
        md += f", {pct(k['year_growth_pct'])})." if k["year_growth_pct"] is not None else ")."
        comps = [_table("levels", "By level group", rows, w)] if rows else []
        return done(md, comps, "headcount and growth", "hc")

    # one scope: its attrition in the three windows
    comp = {
        "id": "windows",
        "type": "table",
        "title": f"{label}: attrition by window",
        "columns": ["Voluntary", "Involuntary", "Total", "Separations"],
        "rows": [
            {
                "label": {
                    "1m": "Last month (annualised)",
                    "3m": "Last 3 months (annualised)",
                    "12m": "Last 12 months",
                }[w_],
                "values": {
                    "Voluntary": fact(k["voluntary_" + w_]["rate"], "%", pct(k["voluntary_" + w_]["rate"])),
                    "Involuntary": fact(
                        k["involuntary_" + w_]["rate"], "%", pct(k["involuntary_" + w_]["rate"])
                    ),
                    "Total": fact(k["total_" + w_]["rate"], "%", pct(k["total_" + w_]["rate"])),
                    "Separations": fact(k["total_" + w_]["n"], "n", _n(k["total_" + w_]["n"])),
                },
            }
            for w_ in ("1m", "3m", "12m")
        ],
        "rows_total": 3,
    }
    if r.count:
        md = f"{label}: **{_n(k[key]['n'])}** {r.kind} separations over {wn} (headcount {_n(k['hc_end'])})."
    else:
        md = f"{label}: {kn} over {wn} is **{pct(k[key]['rate'])}** ({_n(k[key]['n'])} separations, headcount {_n(k['hc_end'])})."
        if r.kind == "total":
            md += f" Voluntary {pct(k['voluntary_' + w]['rate'])}, involuntary {pct(k['involuntary_' + w]['rate'])}."
    return done(md, [comp], kn)


def _compare(question: str, eng: Attrition, r: Read) -> dict[str, Any]:
    w, key = r.window, f"{r.kind}_{r.window}"
    rows, tools = [], []
    scopes = [(None, r.pick[u]) for u in r.units] + [(c, ()) for c in r.countries]
    for country, path in scopes[:4]:
        try:
            v = eng.attrition_view(
                country, *path, *([None] * (4 - len(path))), r.levels[0] if r.levels else None
            )
        except LookupError as e:
            return _refuse(question, str(e))
        rows.append({"label": v["label"], **v["kpi"]})
        tools.append({"tool": "attrition.engine", "args": {"country": country, "path": list(path)}})
    ordered = sorted(rows, key=lambda x: -(x[key]["rate"] or 0))
    md = (
        f"{KIND_NAME[r.kind].capitalize()} over {WINDOW_NAME[w]}: "
        + "; ".join(f"**{x['label']}** {pct(x[key]['rate'])}" for x in ordered)
        + "."
    )
    return result(
        md=md,
        understood=f"comparison of {', '.join(x['label'] for x in rows)}",
        components=[_table("compare", f"Comparison ({w.upper()})", ordered, w)],
        tools=tools,
        steps=_next("attr"),
    )
