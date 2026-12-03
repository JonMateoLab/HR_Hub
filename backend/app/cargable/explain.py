"""Answers to structured questions (see ``understand``): problems, why, where it rose or fell, and a cut by one dimension.

Every figure is a row of the same views the portal shows (``views._row`` through ``report._table``): the same aggregation, the
same goals, the same hours. This module chooses WHICH rows to show and writes the sentences around them; it computes nothing new,
except the two derived quantities it names out loud: the hours a unit is short of its goal ((chg - goal) x SAH) and the change in
chargeability against the previous cut.

TRACE: spec §2.3, §5
"""

from __future__ import annotations

from typing import Any

import pandas as pd

from app.cargable import alerts as alerts_mod
from app.cargable import report, views
from app.cargable.fmt import kusd, num, pct, pp
from app.cargable.kit import CATEGORY_NAMES, fact, result, table
from app.cargable.repo import StoredLoad
from app.cargable.understand import LABEL, Plan, Scope

SEP = views.SEP
DIRECT = views.DIRECT
MIN_FTE = 10  # rows with fewer people are in the table, not in the sentences
TOP = 3


# ------------------------------------------------------------------------------------------------------- the slice
def _sub(fact_: pd.DataFrame, scope: Scope) -> pd.DataFrame:
    f = fact_
    if scope.path:
        f = f[(f["node_path"] == scope.path) | f["node_path"].str.startswith(scope.path + SEP)]
    if scope.country:
        f = f[f["country"] == scope.country]
    if scope.industry:
        f = f[f["industry"] == scope.industry]
    if scope.level:
        f = f[f["level"] == scope.level]
    return f


def _kind(scope: Scope) -> str:
    """Where an official target may apply: only to a whole service with no other cut (anything else has the dynamic goal)."""
    only_path = scope.path and not (scope.country or scope.industry or scope.level)
    return "l3" if only_path and SEP not in scope.path else "none"


def _head(sub: pd.DataFrame, goals: pd.DataFrame, period: str, scope: Scope) -> dict[str, Any]:
    r = views._scoped(sub, goals, period, _kind(scope))
    return views._row(scope.label(), r, float(r["fte"]) if pd.notna(r["fte"]) else None)


def _children(sub: pd.DataFrame, goals: pd.DataFrame, period: str, scope: Scope, node_fte: float) -> list[dict[str, Any]]:
    """The units one level below the scope's node (every service when there is no node). People of the node itself: «(direct)»."""
    prefix = scope.path
    if not prefix and not (scope.country or scope.industry or scope.level):
        return report._table(sub, goals, period, "l3", node_fte, official=True)

    def child(p: str) -> str:
        if not prefix:
            return p.split(SEP)[0]
        return DIRECT if p == prefix else p[len(prefix) + len(SEP) :].split(SEP)[0]

    d = sub.assign(_child=sub["node_path"].map(child))
    if not prefix:
        d = d[~d["_child"].isin(views.hidden_units())]
    return report._table(d, goals, period, "_child", node_fte)


def _rows(sub: pd.DataFrame, goals: pd.DataFrame, period: str, scope: Scope, dim: str | None, node_fte: float) -> tuple[list[dict[str, Any]], str]:
    """The rows a question is about and what to call them: a dimension if one was asked, else the units below the node."""
    if dim and dim != "org":
        return report._table(sub, goals, period, dim, node_fte), LABEL[dim]
    rows = _children(sub, goals, period, scope, node_fte)
    real = [r for r in rows if r["label"] != DIRECT]
    if real:
        return rows, "units within " + (scope.path.split(SEP)[-1] if scope.path else scope.label())
    return report._table(sub, goals, period, "level", node_fte), "level groups"  # a leaf has no sub-units: cut it by level


def _ref(scope: Scope) -> str:
    """How to name the scope inside a follow-up question the parser will read back."""
    parts = []
    if scope.path:
        segs = scope.path.split(SEP)
        parts.append(f"{segs[-1]} in {segs[-2]}" if len(segs) > 1 else segs[0])
    if scope.industry:
        parts.append(f"{scope.industry} as an industry")
    if scope.country:
        parts.append(scope.country)
    if scope.level:
        parts.append(scope.level)
    return " in ".join(parts) or "Iberia"


def _vs(mine: float | None, other: float | None) -> str:
    """How a slice compares with Iberia, in words: «0,1 pp below it», or «the same» when they are within a tenth of a point."""
    if mine is None or other is None:
        return "no comparison"
    d = (mine - other) * 100
    return "the same as Iberia" if abs(d) < 0.05 else f"{num(abs(d))} pp {'above' if d > 0 else 'below'} it"


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:]


def _estimate(row: dict[str, Any]) -> str:
    return ", estimated target" if row.get("goal_source") == "dynamic" else ""


def _listing(rows: list[dict[str, Any]]) -> str:
    return "; ".join(f"{r['label']} ({pp(r['var_pp'])}, {kusd(r['mon_var_kusd'])})" for r in rows)


def _real(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [r for r in rows if r["label"] != DIRECT and not r["label"].startswith("(") and (r["fte"] or 0) >= MIN_FTE]


# ------------------------------------------------------------------------------------------------------ the answers
def _problems(ctx: dict[str, Any]) -> dict[str, Any]:
    head, rows, what, scope, period, plan = ctx["head"], ctx["rows"], ctx["what"], ctx["scope"], ctx["period"], ctx["plan"]
    bad = sorted((r for r in _real(rows) if r["var_pp_exact"] is not None and r["var_pp_exact"] < 0), key=lambda r: r["mon_var_kusd"] or 0)
    where = "below" if (head["var_pp"] or 0) < 0 else "above"
    intro = (
        f"{head['label']}: {period} chargeability of {pct(head['chg'])}, {num(abs(head['var_pp'] or 0))} pp {where} its target "
        f"({pct(head['goal'])}{_estimate(head)})."
    )
    if bad:
        body = f" The weakest points ({what}): {_listing(bad[:4])}."
    else:
        body = f" None of the {what} with {MIN_FTE} FTE or more is below its target."
    lead = ("Yes. " if bad else "No. ") if plan.yes_no else ""
    extra = ""
    if ctx["repo"] is not None and scope.path and not (scope.country or scope.industry or scope.level):
        al = alerts_mod.evaluate_for(ctx["repo"], ctx["load"], period)["alerts"]
        inside = [a for a in al if a.get("kind") != "level" and (a["path"] == scope.path or a["path"].startswith(scope.path + SEP))]
        if inside:
            top = inside[0]
            extra = f" Active alerts within {scope.path.split(SEP)[-1]}: {len(inside)}; the most serious, {top['label']} ({pp(top['var_pp'])})."
    ordered = sorted(rows, key=lambda r: (r["mon_var_kusd"] is None, r["mon_var_kusd"] or 0))
    steps = []
    if bad and scope.path:
        steps.append(f"Why is the chargeability of {bad[0]['label']} in {scope.path.split(SEP)[-1]} low?")
    elif bad and what in ("units within " + (scope.path.split(SEP)[-1] if scope.path else scope.label()),):
        steps.append(f"Why is the chargeability of {bad[0]['label']} low?")
    steps += [f"Where has the chargeability of {_ref(scope)} increased?", "How has chargeability evolved by cut?"]
    return result(
        md=lead + intro + body + extra,
        understood=f"problems in {scope.label()} ({what}) · {ctx['ptxt']}",
        components=[table("t1", f"{_cap(what)}, from most to least impact", ordered, head, limit=40)],
        tools=[{"tool": "cargable.explain.problems", "args": {"scope": scope.label(), "period": period}}],
        steps=steps[:3],
    )


def _movement(ctx: dict[str, Any]) -> dict[str, Any]:
    """Where chargeability rose or fell against the previous cut (the same slice, the same grouping, one cut earlier)."""
    head, rows, what, scope, period, plan, load, repo = (ctx[k] for k in ("head", "rows", "what", "scope", "period", "plan", "load", "repo"))
    prev = repo.get_previous(load.load_id) if repo is not None else None
    up = plan.intent == "increase"
    if prev is None:
        return result(md="There is no previous cut to compare with: this is the first.", understood=f"changes in {scope.label()}",
                      components=[], tools=[], steps=["How are we doing?"], outcome="clarify")
    psub = _sub(prev.fact, scope)
    if psub[psub["period_type"] == period].empty:
        return result(md=f"{scope.label()} has no data in the previous cut ({prev.manifest['as_of'][0]}).", understood=f"changes in {scope.label()}",
                      components=[], tools=[], steps=["How are we doing?"], outcome="clarify")
    phead = _head(psub, prev.goals, period, scope)
    prows, _ = _rows(psub, prev.goals, period, scope, plan.dim, phead["fte"] or 0.0)
    before = {r["label"]: r for r in prows}
    moves = []
    for r in _real(rows):
        p = before.get(r["label"])
        if p is not None and r["chg"] is not None and p["chg"] is not None:
            moves.append({**r, "prev_chg_cut": p["chg"], "delta": (r["chg"] - p["chg"]) * 100})
    moves.sort(key=lambda r: -r["delta"] if up else r["delta"])
    other = sorted(moves, key=lambda r: r["delta"] if up else -r["delta"])
    prev_date = prev.manifest["as_of"][0]

    def line(rs: list[dict[str, Any]]) -> str:
        return "; ".join(f"{r['label']} ({pp(r['delta'])}: from {pct(r['prev_chg_cut'])} to {pct(r['chg'])})" for r in rs)

    whole = (head["chg"] - phead["chg"]) * 100 if head["chg"] is not None and phead["chg"] is not None else None
    first = [r for r in moves if (r["delta"] > 0) == up][:TOP]
    second = [r for r in other if (r["delta"] > 0) != up][:TOP]
    md = f"{scope.label()}: {pct(head['chg'])} against {pct(phead['chg'])} in the previous cut ({prev_date}), {pp(whole)}."
    md += f" {'Rises' if up else 'Falls'} the most: {line(first)}." if first else f" None of the {what} {'rises' if up else 'falls'}."
    if second:
        md += f" {'Falls' if up else 'Rises'} the most: {line(second)}."
    cols = ["Chargeability", "Previous cut", "Change", "FTE"]
    comp = {
        "id": "t1",
        "type": "table",
        "title": f"{_cap(what)}: change against the previous cut ({prev_date})",
        "columns": cols,
        "rows": [
            {
                "label": r["label"],
                "values": {
                    "Chargeability": fact(r["chg"], "%", pct(r["chg"])),
                    "Previous cut": fact(r["prev_chg_cut"], "%", pct(r["prev_chg_cut"])),
                    "Change": fact(r["delta"], "pp", pp(r["delta"])),
                    "FTE": fact(r["fte"], "FTE", num(r["fte"] or 0, 0)),
                },
            }
            for r in moves[:12]
        ],
        "rows_total": len(moves),
    }
    return result(
        md=md,
        understood=f"{'increases' if up else 'decreases'} in chargeability in {scope.label()} against the previous cut · {ctx['ptxt']}",
        components=[comp],
        tools=[{"tool": "cargable.explain.movement", "args": {"scope": scope.label(), "period": period, "previous": prev_date}}],
        steps=[f"Where are the problems in {_ref(scope)}?", "How has chargeability evolved by cut?"],
    )


def _why(ctx: dict[str, Any]) -> dict[str, Any]:
    """Why a slice is where it is: how far from its goal, where in it the hours are lost, and what non-chargeable time weighs more."""
    head, rows, what, scope, period, load = (ctx[k] for k in ("head", "rows", "what", "scope", "period", "load"))
    total = views._row("Iberia", views._scoped(load.fact, load.goals, period, "total"))
    var = head["var_pp"]
    if head["goal"] is None or var is None:
        return result(md=f"{head['label']} has no target to compare with, so there is no deviation to explain.",
                      understood=f"why {scope.label()} is where it is", components=[], tools=[], steps=["How are we doing?"], outcome="clarify")
    gaps = []
    for r in _real(rows):
        if r["chg"] is not None and r["goal"] is not None and r["std_hrs"]:
            gaps.append({**r, "gap_h": (r["chg"] - r["goal"]) * r["std_hrs"]})
    short = sorted((g for g in gaps if g["gap_h"] < 0), key=lambda g: g["gap_h"])[:TOP]
    total_gap_h = (head["chg"] - head["goal"]) * head["std_hrs"] if head["std_hrs"] else None
    cats = []
    for lab, mine in (head["categories"] or {}).items():
        ref = (total["categories"] or {}).get(lab)
        if mine is not None and ref is not None:
            cats.append((lab, mine, ref, (mine - ref) * 100))
    heavier = sorted((c for c in cats if c[3] >= 0.2), key=lambda c: -c[3])[:2]
    if var >= 0:
        md = (f"Actually {head['label']} is not below: its {period} chargeability is {pct(head['chg'])}, {pp(var)} against the target "
              f"({pct(head['goal'])}{_estimate(head)}).")
        if short:
            md += f" The weakest inside ({what}): {'; '.join(f'{g['label']} ({pp(g['var_pp'])})' for g in short)}."
    else:
        md = (f"{head['label']} is {num(abs(var))} pp below its target: {pct(head['chg'])} against {pct(head['goal'])}{_estimate(head)} "
              f"({period}), about {num(abs(total_gap_h or 0), 0)} fewer chargeable hours than needed and an impact of {kusd(head['mon_var_kusd'])}. "
              f"Iberia is at {pct(total['chg'])} ({_vs(head['chg'], total['chg'])}).")
        if short:
            md += " Where most hours are lost (" + what + "): " + "; ".join(
                f"{g['label']} ({pct(g['chg'])} against {pct(g['goal'])}, {num(abs(g['gap_h']), 0)} h below, {kusd(g['mon_var_kusd'])})" for g in short) + "."
        if heavier:
            md += " Non-chargeable time above Iberia: " + "; ".join(
                f"{CATEGORY_NAMES.get(c[0], c[0])} {pct(c[1])} against {pct(c[2])} ({pp(c[3])})" for c in heavier) + "."
        elif cats:
            md += " Its non-chargeable time weighs no more than Iberia's in any category: the gap comes from fewer chargeable hours, not from more non-chargeable hours."
    # the table shows EVERY row (so it adds up to the slice): the most hours short of the goal first, small and goal-less rows last
    every = [{**r, "gap_h": (r["chg"] - r["goal"]) * r["std_hrs"] if r["chg"] is not None and r["goal"] is not None and r["std_hrs"] else None} for r in rows]
    ordered = sorted(every, key=lambda g: (g["gap_h"] is None or (g["fte"] or 0) < MIN_FTE, g["gap_h"] or 0))
    comps = [table("t1", f"{_cap(what)}, by hours below target", ordered, head, limit=40)]
    if cats:
        comps.append({
            "id": "t2", "type": "table", "title": f"Non-chargeable time of {scope.label()} against Iberia ({period})",
            "columns": [scope.label(), "Iberia", "Difference"],
            "rows": [{"label": CATEGORY_NAMES.get(lab, lab), "values": {
                scope.label(): fact(mine, "%", pct(mine)), "Iberia": fact(ref, "%", pct(ref)), "Difference": fact(diff, "pp", pp(diff))}}
                for lab, mine, ref, diff in cats],
        })  # fmt: skip
    return result(
        md=md,
        understood=f"why {scope.label()} is where it is · {ctx['ptxt']}",
        components=comps,
        tools=[{"tool": "cargable.explain.why", "args": {"scope": scope.label(), "period": period}}],
        steps=[f"Where are the problems in {_ref(scope)}?", f"Where has the chargeability of {_ref(scope)} increased?", "How are we doing?"],
    )


def _breakdown(ctx: dict[str, Any]) -> dict[str, Any]:
    """«the chargeability of X by Y»: the slice cut by one dimension, biggest first."""
    head, rows, what, scope, period = (ctx[k] for k in ("head", "rows", "what", "scope", "period"))
    ranked = [r for r in _real(rows) if r["var_pp_exact"] is not None]
    md = f"{head['label']} by {what} ({period}): total chargeability {pct(head['chg'])}, {pp(head['var_pp'])} against the target ({pct(head['goal'])}{_estimate(head)})."
    if ranked:
        lo, hi = min(ranked, key=lambda r: r["var_pp_exact"]), max(ranked, key=lambda r: r["var_pp_exact"])
        md += f" The lowest against its target is {lo['label']} ({pp(lo['var_pp'])}); the highest, {hi['label']} ({pp(hi['var_pp'])})."
    ordered = sorted(rows, key=lambda r: -(r["fte"] or 0))
    return result(
        md=md,
        understood=f"chargeability of {scope.label()} by {what} · {ctx['ptxt']}",
        components=[table("t1", f"{head['label']} by {what}", ordered, head, limit=25)],
        tools=[{"tool": "cargable.explain.breakdown", "args": {"scope": scope.label(), "dim": what, "period": period}}],
        steps=[f"Where are the problems in {_ref(scope)}?", f"Where has the chargeability of {_ref(scope)} increased?", "How are we doing?"],
    )


# ----------------------------------------------------------------------------------------------------------- entry
def run(plan: Plan, load: StoredLoad, period: str, ptxt: str, repo: Any | None) -> dict[str, Any]:
    """The answer to a parsed question. ``plan.clarify`` options (an ambiguous name) come back as buttons, never a guess."""
    scope = plan.scope
    if plan.clarify:
        return result(
            md=f"«{plan.ambiguous}» can mean more than one thing. Which do you mean?",
            understood=f"a question about «{plan.ambiguous}», which has several meanings",
            components=[], tools=[], steps=[], outcome="clarify", clarify=plan.clarify,
        )  # fmt: skip
    sub = _sub(load.fact, scope)
    if sub[sub["period_type"] == period].empty:
        return result(md=f"There is no data for {scope.label()} in this cut.", understood=f"{scope.label()}", components=[], tools=[],
                      steps=["How are we doing?"], outcome="clarify")
    head = _head(sub, load.goals, period, scope)
    rows, what = _rows(sub, load.goals, period, scope, plan.dim, head["fte"] or 0.0)
    ctx = {"head": head, "rows": rows, "what": what, "scope": scope, "period": period, "plan": plan, "load": load, "repo": repo, "ptxt": ptxt}
    handler = {"why": _why, "problems": _problems, "increase": _movement, "decrease": _movement}.get(plan.intent or "", _breakdown)
    return handler(ctx)
