"""Ask: a question (English, Spanish or Portuguese) -> an English answer built ONLY from ``views`` / ``alerts``.

Deterministic and stateless: no LLM, nothing is computed here. The question is mapped to one of a few intents by keywords,
the matching view is read and its figures are formatted. What it cannot map it says so and offers questions it can answer.
The answer has the shape the portal's Ask page renders (``answer_md``, ``components``, ``next_steps``...).

Keywords are read from the normalised question (lower case, no accents), so «evolución», «evolução» and «evolution» are
all matched by ``evolu``; each pattern lists the three languages side by side.

TRACE: spec §5-6 (views and alerts are the single source of every figure)
"""

from __future__ import annotations

import re
from typing import Any

from app.cargable import alerts as alerts_mod
from app.cargable import explain, understand, views
from app.cargable.fmt import kusd as _kusd
from app.cargable.fmt import num as _num
from app.cargable.fmt import pct as _pct
from app.cargable.fmt import pp as _pp
from app.cargable.kit import CATEGORY_NAMES
from app.cargable.kit import fact as _fact
from app.cargable.kit import norm as _norm
from app.cargable.kit import result as _result
from app.cargable.kit import table as _table
from app.cargable.repo import StoredLoad
from app.hr_semantic import load

SUGGESTIONS = [
    "How are we doing?",
    "Which services are furthest below target?",
    "What alerts are there and what explains them?",
    "How has chargeability evolved by cut?",
]
ALERTS_Q = "What alerts are there and what explains them?"
SERVICES_Q = "Which services are furthest below target?"
EVOLUTION_Q = "How has chargeability evolved by cut?"
COUNTRY_Q = "And by country?"
OVERALL_Q = "How are we doing?"

# Keywords, English | Spanish | Portuguese, on the normalised question: they live in the semantic layer
# (config/hr_semantic/chargeability/vocabulary.yaml), not here.
_CAT = load("chargeability")
P_QTD = _CAT.pattern("qtd")
P_PTD = _CAT.pattern("ptd")
P_ALERTS = _CAT.pattern("alerts")
P_ALERT_OR_EVOLUTION = _CAT.pattern("alert_or_evolution")
P_EVOLUTION = _CAT.pattern("evolution")
P_COUNTRY = _CAT.pattern("country")
P_MGMT = _CAT.pattern("mgmt")
P_JOBFAM = _CAT.pattern("jobfam")
P_INDUSTRY = _CAT.pattern("industry")
P_SERVICES = _CAT.pattern("services")
P_LEVELS = _CAT.pattern("levels")
P_CATEGORIES = _CAT.pattern("categories")
P_QUALITY = _CAT.pattern("quality")
P_OVERALL = _CAT.pattern("overall")

# What a question can ask the hours of: the five non-chargeable categories and the chargeable hours. col is the fact column.
HOURS_MEASURES = _CAT.hours_measures()
EVOLUTION_WORDS = P_EVOLUTION  # the same words say «evolution» of hours as of chargeability

SEVERITY_TEXT = {"ALERTA": "ALERT", "REVISAR": "REVIEW", "INFO": "INFO"}  # the API's internal values, as shown


def _kpi(cid: str, label: str, row: dict[str, Any]) -> dict[str, Any]:
    notes = []
    if row.get("goal") is not None:
        notes.append(
            f"Target {_pct(row['goal'])} ({'official' if row.get('goal_source') == 'official' else 'dynamic'}); gap {_pp(row.get('var_pp'))}"
        )
    if row.get("mon_var_kusd") is not None:
        notes.append(f"Monetized impact {_kusd(row['mon_var_kusd'])}")
    if row.get("var_prev_pp") is not None:
        notes.append(
            f"Vs the previous period {_pp(row['var_prev_pp'])}"
            + (" (estimate)" if row.get("prev_is_estimate") else "")
        )
    return {
        "id": cid,
        "type": "kpi",
        "label": label,
        "value": _fact(row.get("chg"), "%", _pct(row.get("chg"))),
        "notes": notes,
    }


def _all_rows(load: StoredLoad, period: str) -> list[tuple[str, dict[str, Any]]]:
    """Every named node we can quote in one line: services, levels, countries, mgmt levels, job families, industries."""
    pairs: list[tuple[str, dict[str, Any]]] = []
    for r in views.by_service(load, period)["rows"]:
        pairs.append(("service", r))
    for r in views.by_level(load, period)["rows"]:
        pairs.append(("level", r))
    for dim, name in (
        ("country", "country"),
        ("mgmt_level", "management level"),
        ("job_family", "job family"),
        ("industry", "industry"),
    ):
        for r in views.by_dimension(load, period, dim)["rows"]:
            pairs.append((name, r))
    return pairs


def _hours_evolution(loads: list[StoredLoad], period: str, col: str, name: str) -> dict[str, Any]:
    """Per cut: the hours of one category (summed over Iberia), the standard available hours (SAH) and the share of the SAH."""
    rows, prev = [], None
    for ld in sorted(loads, key=lambda x: x.manifest["as_of"][0]):
        d = ld.fact[ld.fact["period_type"] == period]
        hours, sah = float(d[col].fillna(0).sum()), float(d["std_hrs"].fillna(0).sum())
        share = hours / sah if sah > 0 else None
        delta = None if prev is None or share is None else (share - prev) * 100
        rows.append({"as_of": ld.manifest["as_of"][0], "hours": hours, "sah": sah, "share": share, "delta_pp": delta})
        prev = share
    return {"rows": rows}


def _worst_first(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Rows from the furthest below target to the furthest above it. A row with no target has no deviation to rank:
    it goes LAST (never in the middle as if it were on target)."""
    return sorted(rows, key=lambda r: (r["var_pp_exact"] is None, r["var_pp_exact"] or 0))


def _worst_sentence(by: str, rows: list[dict[str, Any]]) -> str:
    """The headline of a breakdown already sorted by ``_worst_first``."""
    ranked = [r for r in rows if r["var_pp_exact"] is not None]
    if not ranked:
        return f"By **{by}**, no node has a target to compare with."
    worst = ranked[0]
    tail = " The table runs from worst to best" + ("; rows with no target come last." if len(ranked) < len(rows) else ".")
    return f"By **{by}**, the one furthest from its target is **{worst['label']}** ({_pp(worst['var_pp'])}, impact {_kusd(worst['mon_var_kusd'])})." + tail


def answer(question: str, load: StoredLoad, period: str, repo: Any | None = None) -> dict[str, Any]:
    q = _norm(question)
    if re.search(P_QTD, q):
        period = "QTD"
    elif re.search(P_PTD, q):
        period = "PTD"
    ptxt = "quarter to date (QTD)" if period == "QTD" else "period to date (PTD)"
    scope = f"Iberia · cut of {(load.manifest.get('as_of') or ['?'])[0]} · {ptxt}"
    follow = [ALERTS_Q, COUNTRY_Q, EVOLUTION_Q]

    # 0) a hidden unit: no figures about it, only that it is not shown (and the alert, when it has people it must not have)
    for unit in sorted(views.hidden_units()):
        if _norm(unit) in q:
            md = f"No data is shown for **{unit}**."
            if unit in views.no_people_units():
                leaves = load.fact[(load.fact["period_type"] == period) & (load.fact["l3"] == unit)]
                if float(leaves["fte"].fillna(0).clip(lower=0).sum()) > 0:
                    md += " There is an active data-quality alert about that unit: see the Alerts page, «Data quality» tab."
            return _result(
                md=md,
                understood=f"{unit} is not shown",
                components=[],
                tools=[],
                steps=[ALERTS_Q, OVERALL_Q],
                outcome="clarify",
            )

    # 0b) a structured question about a named slice (problems, why, where it rose, a cut by one dimension): read as pieces
    plan = understand.parse(question, load)
    if plan is not None:
        return explain.run(plan, load, period, ptxt, repo)

    # 1) a named node ("Digital Core", "Manager", "Portugal") -> its figures
    hits = [
        (kind, r)
        for kind, r in _all_rows(load, period)
        if len(r["label"]) > 3 and _norm(r["label"]) in q and not r["label"].startswith("(")
    ]
    hits.sort(key=lambda kr: -len(kr[1]["label"]))
    if hits and not re.search(P_ALERT_OR_EVOLUTION, q):
        kind, r = hits[0]
        tools = [{"tool": "cargable.views", "args": {"period": period, "node": r["label"]}}]
        md = (
            f"**{r['label']}** ({kind}) has a chargeability of **{_pct(r['chg'])}** against a target of {_pct(r['goal'])} "
            f"({_pp(r['var_pp'])}); monetized impact {_kusd(r['mon_var_kusd'])} with {_num(r['fte'], 0)} FTE."
        )
        return _result(
            md=md,
            understood=f"chargeability of {r['label']} · {scope}",
            components=[_kpi("k1", r["label"], r)],
            tools=tools,
            steps=follow,
        )

    # 2) alerts and causes
    if re.search(P_ALERTS, q):
        alerts = alerts_mod.evaluate_for(repo, load, period) if repo else alerts_mod.evaluate(load, period)
        items = alerts["alerts"]
        n_a = sum(1 for a in items if a["severity"] == "ALERTA")
        lines = [f"There are **{len(items)}** business alerts ({n_a} ALERT, {len(items) - n_a} REVIEW). The most important:"]
        for a in items[:5]:
            lines.append(
                f"- **{SEVERITY_TEXT.get(a['severity'], a['severity'])}** · {a['label']}: {_pct(a['chg'])} against {_pct(a['goal'])} ({_pp(a['var_pp'])}); impact {_kusd(a['mon_var_kusd'])}."
            )
        rows = [
            {
                "label": a["label"],
                "chg": a["chg"],
                "goal": a["goal"],
                "var_pp": a["var_pp"],
                "fte": a["fte"],
                "mon_var_kusd": a["mon_var_kusd"],
            }
            for a in items
        ]
        comps = [_table("t1", "Business alerts", rows, limit=10)] if rows else []
        md = "\n".join(lines) if items else "There are no business alerts in this cut."
        return _result(
            md=md,
            understood=f"alerts and their causes · {scope}",
            components=comps,
            tools=[{"tool": "cargable.alerts", "args": {"period": period}}],
            steps=[SERVICES_Q, EVOLUTION_Q],
        )

    # 2b) evolution of HOURS (one category, or the chargeable hours): the sum per cut and its share of the SAH
    measure = next(((col, name) for pat, col, name in HOURS_MEASURES if re.search(pat, q)), None)
    if measure and re.search(EVOLUTION_WORDS, q):
        col, name = measure
        ev = _hours_evolution(repo.get_all() if repo else [load], period, col, name)["rows"]
        label = f"{name.capitalize() if col == 'chg_hrs' else name} hours"
        comp = {
            "id": "t1",
            "type": "table",
            "title": f"{label} by cut ({period})",
            "columns": [label, "SAH", "% of SAH", "vs previous cut"],
            "rows": [
                {
                    "label": r["as_of"],
                    "values": {
                        label: _fact(r["hours"], "h", _num(r["hours"], 0)),
                        "SAH": _fact(r["sah"], "h", _num(r["sah"], 0)),
                        "% of SAH": _fact(r["share"], "%", _pct(r["share"])),
                        "vs previous cut": _fact(r["delta_pp"], "pp", _pp(r["delta_pp"]) if r["delta_pp"] is not None else "—"),
                    },
                }
                for r in ev
            ],
            "rows_total": len(ev),
        }
        a, b = ev[0], ev[-1]
        what = "chargeable" if col == "chg_hrs" else name
        md = (
            f"The {what} hours ({period}) go from **{_num(a['hours'], 0)} h** ({_pct(a['share'])} of SAH) on {a['as_of']} "
            f"to **{_num(b['hours'], 0)} h** ({_pct(b['share'])}) on {b['as_of']}, over {len(ev)} cuts. "
            f"SAH are the standard available hours; "
            + ("in PTD each cut counts only the hours of the current period." if period == "PTD" else "in QTD each cut accumulates the quarter.")
        )
        other = "QTD" if period == "PTD" else "PTD"
        return _result(
            md=md,
            understood=f"evolution of the {what} hours (sum by cut and % of SAH) · {ptxt}",
            components=[comp],
            tools=[{"tool": "cargable.facts.hours", "args": {"measure": col, "period": period}}],
            steps=[f"How have the {what} hours evolved in {other}?" if col == "chg_hrs" else f"How have the hours of {name} evolved in {other}?", EVOLUTION_Q, OVERALL_Q],
        )

    # 3) evolution by cut
    if re.search(P_EVOLUTION, q):
        ev = views.evolution(repo.get_all() if repo else [load], period)
        pts = ev["points"]
        rows = [
            {
                "label": p["as_of"],
                "chg": p["chg"],
                "goal": p["goal"],
                "var_pp": p["var_pp"],
                "fte": p["fte"],
                "mon_var_kusd": p["mon_var_kusd"],
            }
            for p in pts
        ]
        first, last = pts[0], pts[-1]
        md = (
            f"Chargeability goes from **{_pct(first['chg'])}** ({first['as_of']}) to **{_pct(last['chg'])}** ({last['as_of']}), "
            f"{_pp((last['chg'] - first['chg']) * 100)} over {len(pts)} cuts; the target of the latest cut is {_pct(last['goal'])}."
        )
        return _result(
            md=md,
            understood=f"evolution by cut · {ptxt}",
            components=[_table("t1", "Evolution by cut", rows, limit=20)],
            tools=[{"tool": "cargable.evolution", "args": {"period": period}}],
            steps=[ALERTS_Q, OVERALL_Q],
        )

    # 4) a breakdown
    dims = _CAT.breakdowns()
    for pat, dim, name in dims:
        if re.search(pat, q):
            v = views.by_dimension(load, period, dim)
            rows = _worst_first(v["rows"])
            md = _worst_sentence(name, rows)
            return _result(
                md=md,
                understood=f"chargeability by {name} · {scope}",
                components=[_table("t1", f"By {name}", rows, v["node"])],
                tools=[{"tool": "cargable.views.dimension", "args": {"dim": dim, "period": period}}],
                steps=follow,
            )
    if re.search(P_SERVICES, q):
        v = views.by_service(load, period)
        rows = _worst_first(v["rows"])
        md = _worst_sentence("service", rows)
        return _result(
            md=md,
            understood=f"chargeability by service · {scope}",
            components=[_table("t1", "By service", rows)],
            tools=[{"tool": "cargable.views.service", "args": {"period": period}}],
            steps=[COUNTRY_Q, ALERTS_Q],
        )
    if re.search(P_LEVELS, q):
        v = views.by_level(load, period)
        rows = _worst_first(v["rows"])
        md = _worst_sentence("level", rows)
        return _result(
            md=md,
            understood=f"chargeability by level · {scope}",
            components=[_table("t1", "By level", rows)],
            tools=[{"tool": "cargable.views.level", "args": {"period": period}}],
            steps=follow,
        )

    # 5) how the hours are spent (non-chargeable categories)
    if re.search(P_CATEGORIES, q):
        s = views.summary(load, period)
        cats = s["categories"]
        biggest = max(cats.items(), key=lambda kv: kv[1]["pct"])
        asked = measure[1] if measure and measure[1] in cats else None  # the question named one category: answer about THAT one
        if asked:
            md = (
                f"The hours of **{asked}** ({period}) are **{_num(cats[asked]['hours'], 0)} h**, {_pct(cats[asked]['pct'])} of SAH "
                f"(standard available hours). The table shows every non-chargeable category."
            )
        else:
            md = (
                f"Of the standard hours, the biggest non-chargeable category is **{CATEGORY_NAMES.get(biggest[0], biggest[0])}** with {_pct(biggest[1]['pct'])} "
                f"({_num(biggest[1]['hours'], 0)} h)."
            )
        comp = {
            "id": "t1",
            "type": "table",
            "title": "Non-chargeable hours (% of the standard hours)",
            "columns": ["% of hours", "Hours"],
            "rows": [
                {
                    "label": CATEGORY_NAMES.get(k, k),
                    "values": {
                        "% of hours": _fact(v["pct"], "%", _pct(v["pct"])),
                        "Hours": _fact(v["hours"], "h", _num(v["hours"], 0)),
                    },
                }
                for k, v in cats.items()
            ],
        }
        return _result(
            md=md,
            understood=f"non-chargeable hours · {scope}",
            components=[comp],
            tools=[{"tool": "cargable.views.summary", "args": {"period": period}}],
            steps=follow,
        )

    # 6) data quality
    if re.search(P_QUALITY, q):
        s = views.summary(load, period)
        dq = s["dq"]
        md = f"Data-quality checks of this cut: **{dq['ok']}** passed, **{dq['warn']}** with a warning and **{dq['fail']}** failed. The detail is on the Quality page."
        return _result(
            md=md,
            understood=f"data quality · {scope}",
            components=[],
            tools=[{"tool": "cargable.views.summary", "args": {"period": period}}],
            steps=follow,
            outcome="verified",
        )

    # 7) overall (also the default for "how are we doing")
    if re.search(P_OVERALL, q):
        s = views.summary(load, period)
        t = s["total"]
        md = (
            f"In **Iberia** the chargeability for the {ptxt} is **{_pct(t['chg'])}**, against a target of {_pct(t['goal'])} "
            f"({_pp(t['var_pp'])}). Monetized impact: {_kusd(t['mon_var_kusd'])}, with {_num(t['fte'], 0)} FTE."
        )
        return _result(
            md=md,
            understood=f"how chargeability is doing · {scope}",
            components=[_kpi("k1", "Chargeability Iberia", t)],
            tools=[{"tool": "cargable.views.summary", "args": {"period": period}}],
            steps=[SERVICES_Q, *follow[:2]],
        )

    return _result(
        md=(
            "I can't answer that yet: for now I answer about **chargeability**, its targets, "
            "services, levels, countries, alerts and evolution by cut. Try one of these."
        ),
        understood="I could not relate the question to chargeability data",
        components=[],
        tools=[],
        steps=SUGGESTIONS,
        outcome="clarify",
    )
