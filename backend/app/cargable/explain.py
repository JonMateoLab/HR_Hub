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
    for col in ("country", "industry", "level", "mgmt_level", "job_family"):
        value = getattr(scope, col)
        if value:
            f = f[f[col] == value]
    return f


def _cuts(scope: Scope) -> bool:
    """True when the scope cuts by anything other than the organisation node."""
    return bool(scope.country or scope.industry or scope.level or scope.mgmt_level or scope.job_family)


def _kind(scope: Scope) -> str:
    """Where an official target may apply: the root with no cut at all, or a whole service with no other cut.

    Anything else gets the dynamic goal (spec §2.3): a filtered slice never inherits the official target.
    """
    if not scope.filtered:
        return "total"
    only_path = scope.path and not _cuts(scope)
    return "l3" if only_path and SEP not in scope.path else "none"


def _head(sub: pd.DataFrame, goals: pd.DataFrame, period: str, scope: Scope) -> dict[str, Any]:
    r = views._scoped(sub, goals, period, _kind(scope))
    return views._row(scope.label(), r, float(r["fte"]) if pd.notna(r["fte"]) else None)


def _children(sub: pd.DataFrame, goals: pd.DataFrame, period: str, scope: Scope, node_fte: float) -> list[dict[str, Any]]:
    """The units one level below the scope's node (every service when there is no node). People of the node itself: «(directos)»."""
    prefix = scope.path
    if not prefix and not _cuts(scope):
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
        return rows, "unidades dentro de " + (scope.path.split(SEP)[-1] if scope.path else scope.label())
    return report._table(sub, goals, period, "level", node_fte), "niveles de gestión"  # a leaf has no sub-units: cut it by level


def _ref(scope: Scope) -> str:
    """How to name the scope inside a follow-up question the parser will read back."""
    parts = []
    if scope.path:
        segs = scope.path.split(SEP)
        parts.append(f"{segs[-1]} de {segs[-2]}" if len(segs) > 1 else segs[0])
    if scope.industry:
        parts.append(f"{scope.industry} como industria")
    for value in (scope.country, scope.level, scope.mgmt_level, scope.job_family):
        if value:
            parts.append(value)
    return " en ".join(parts) or "Iberia"


def _vs(mine: float | None, other: float | None) -> str:
    """How a slice compares with Iberia, in words: «0,1 pp por debajo», or «igual» when they are within a tenth of a point."""
    if mine is None or other is None:
        return "sin comparación"
    d = (mine - other) * 100
    return "igual que Iberia" if abs(d) < 0.05 else f"{num(abs(d))} pp {'por encima' if d > 0 else 'por debajo'} de ella"


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:]


def _estimate(row: dict[str, Any]) -> str:
    return ", objetivo estimado" if row.get("goal_source") == "dynamic" else ""


def _listing(rows: list[dict[str, Any]]) -> str:
    return "; ".join(f"{r['label']} ({pp(r['var_pp'])}, {kusd(r['mon_var_kusd'])})" for r in rows)


def _real(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [r for r in rows if r["label"] != DIRECT and not r["label"].startswith("(") and (r["fte"] or 0) >= MIN_FTE]


# ------------------------------------------------------------------------------------------------------ the answers
def _problems(ctx: dict[str, Any]) -> dict[str, Any]:
    head, rows, what, scope, period, plan = ctx["head"], ctx["rows"], ctx["what"], ctx["scope"], ctx["period"], ctx["plan"]
    bad = sorted((r for r in _real(rows) if r["var_pp_exact"] is not None and r["var_pp_exact"] < 0), key=lambda r: r["mon_var_kusd"] or 0)
    where = "por debajo" if (head["var_pp"] or 0) < 0 else "por encima"
    intro = (
        f"{head['label']}: chargeability {period} del {pct(head['chg'])}, {num(abs(head['var_pp'] or 0))} pp {where} del objetivo "
        f"({pct(head['goal'])}{_estimate(head)})."
    )
    if bad:
        body = f" Los puntos más flojos ({what}): {_listing(bad[:4])}."
    else:
        body = f" Ninguna de las filas de {what} con {MIN_FTE} FTE o más está por debajo de su objetivo."
    lead = ("Sí. " if bad else "No. ") if plan.yes_no else ""
    extra = ""
    if ctx["repo"] is not None and scope.path and not _cuts(scope):
        al = alerts_mod.evaluate_for(ctx["repo"], ctx["load"], period)["alerts"]
        inside = [a for a in al if a.get("kind") != "level" and (a["path"] == scope.path or a["path"].startswith(scope.path + SEP))]
        if inside:
            top = inside[0]
            extra = f" Alertas activas dentro de {scope.path.split(SEP)[-1]}: {len(inside)}; la más grave, {top['label']} ({pp(top['var_pp'])})."
    ordered = sorted(rows, key=lambda r: (r["mon_var_kusd"] is None, r["mon_var_kusd"] or 0))
    steps = []
    if bad and scope.path:
        steps.append(f"¿Por qué está bajo el cargable de {bad[0]['label']} de {scope.path.split(SEP)[-1]}?")
    elif bad and what in ("unidades dentro de " + (scope.path.split(SEP)[-1] if scope.path else scope.label()),):
        steps.append(f"¿Por qué está bajo el cargable de {bad[0]['label']}?")
    steps += [f"¿Dónde se ha incrementado el cargable de {_ref(scope)}?", "¿Cómo ha evolucionado la chargeability por corte?"]
    return result(
        md=lead + intro + body + extra,
        understood=f"problemas de {scope.label()} ({what}) · {ctx['ptxt']}",
        components=[table("t1", f"{_cap(what)}, de más a menos impacto", ordered, head, limit=40)],
        tools=[{"tool": "cargable.explain.problems", "args": {"scope": scope.label(), "period": period}}],
        steps=steps[:3],
    )


def _movement(ctx: dict[str, Any]) -> dict[str, Any]:
    """Where chargeability rose or fell against the previous cut (the same slice, the same grouping, one cut earlier)."""
    head, rows, what, scope, period, plan, load, repo = (ctx[k] for k in ("head", "rows", "what", "scope", "period", "plan", "load", "repo"))
    prev = repo.get_previous(load.load_id) if repo is not None else None
    up = plan.intent == "increase"
    if prev is None:
        return result(md="No hay un corte anterior con el que comparar: este es el primero.", understood=f"cambios de {scope.label()}",
                      components=[], tools=[], steps=["¿Cómo vamos?"], outcome="clarify")
    psub = _sub(prev.fact, scope)
    if psub[psub["period_type"] == period].empty:
        return result(md=f"{scope.label()} no tiene datos en el corte anterior ({prev.manifest['as_of'][0]}).", understood=f"cambios de {scope.label()}",
                      components=[], tools=[], steps=["¿Cómo vamos?"], outcome="clarify")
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
        return "; ".join(f"{r['label']} ({pp(r['delta'])}: de {pct(r['prev_chg_cut'])} a {pct(r['chg'])})" for r in rs)

    whole = (head["chg"] - phead["chg"]) * 100 if head["chg"] is not None and phead["chg"] is not None else None
    first = [r for r in moves if (r["delta"] > 0) == up][:TOP]
    second = [r for r in other if (r["delta"] > 0) != up][:TOP]
    md = f"{scope.label()}: {pct(head['chg'])} frente a {pct(phead['chg'])} en el corte anterior ({prev_date}), {pp(whole)}."
    md += f" {'Sube' if up else 'Baja'} más: {line(first)}." if first else f" Ninguna de las filas de {what} {'sube' if up else 'baja'}."
    if second:
        md += f" {'Baja' if up else 'Sube'} más: {line(second)}."
    cols = ["Chargeability", "Corte anterior", "Cambio", "FTE"]
    comp = {
        "id": "t1",
        "type": "table",
        "title": f"{_cap(what)}: cambio frente al corte anterior ({prev_date})",
        "columns": cols,
        "rows": [
            {
                "label": r["label"],
                "values": {
                    "Chargeability": fact(r["chg"], "%", pct(r["chg"])),
                    "Corte anterior": fact(r["prev_chg_cut"], "%", pct(r["prev_chg_cut"])),
                    "Cambio": fact(r["delta"], "pp", pp(r["delta"])),
                    "FTE": fact(r["fte"], "FTE", num(r["fte"] or 0, 0)),
                },
            }
            for r in moves[:12]
        ],
        "rows_total": len(moves),
    }
    return result(
        md=md,
        understood=f"{'subidas' if up else 'bajadas'} de la chargeability en {scope.label()} frente al corte anterior · {ctx['ptxt']}",
        components=[comp],
        tools=[{"tool": "cargable.explain.movement", "args": {"scope": scope.label(), "period": period, "previous": prev_date}}],
        steps=[f"¿Dónde tengo los problemas de {_ref(scope)}?", "¿Cómo ha evolucionado la chargeability por corte?"],
    )


def _why(ctx: dict[str, Any]) -> dict[str, Any]:
    """Why a slice is where it is: how far from its goal, where in it the hours are lost, and what non-chargeable time weighs more."""
    head, rows, what, scope, period, load = (ctx[k] for k in ("head", "rows", "what", "scope", "period", "load"))
    total = views._row("Iberia", views._scoped(load.fact, load.goals, period, "total"))
    var = head["var_pp"]
    if head["goal"] is None or var is None:
        return result(md=f"{head['label']} no tiene objetivo con el que comparar, así que no hay una desviación que explicar.",
                      understood=f"por qué de {scope.label()}", components=[], tools=[], steps=["¿Cómo vamos?"], outcome="clarify")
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
        md = (f"En realidad {head['label']} no está por debajo: su chargeability {period} es del {pct(head['chg'])}, {pp(var)} frente al objetivo "
              f"({pct(head['goal'])}{_estimate(head)}).")
        if short:
            md += f" Lo más flojo dentro ({what}): {'; '.join(f'{g['label']} ({pp(g['var_pp'])})' for g in short)}."
    else:
        md = (f"{head['label']} está {num(abs(var))} pp por debajo de su objetivo: {pct(head['chg'])} frente a {pct(head['goal'])}{_estimate(head)} "
              f"({period}), unas {num(abs(total_gap_h or 0), 0)} h cargables menos de las necesarias y un impacto de {kusd(head['mon_var_kusd'])}. "
              f"Iberia está en {pct(total['chg'])} ({_vs(head['chg'], total['chg'])}).")
        if short:
            md += " Dónde se pierden más horas (" + what + "): " + "; ".join(
                f"{g['label']} ({pct(g['chg'])} frente a {pct(g['goal'])}, {num(abs(g['gap_h']), 0)} h por debajo, {kusd(g['mon_var_kusd'])})" for g in short) + "."
        if heavier:
            md += " Tiempo no cargable por encima de Iberia: " + "; ".join(
                f"{CATEGORY_NAMES.get(c[0], c[0])} {pct(c[1])} frente a {pct(c[2])} ({pp(c[3])})" for c in heavier) + "."
        elif cats:
            md += " Su tiempo no cargable no pesa más que el de Iberia en ninguna categoría: el desvío viene de menos horas cargables, no de más horas no cargables."
    # the table shows EVERY row (so it adds up to the slice): the most hours short of the goal first, small and goal-less rows last
    every = [{**r, "gap_h": (r["chg"] - r["goal"]) * r["std_hrs"] if r["chg"] is not None and r["goal"] is not None and r["std_hrs"] else None} for r in rows]
    ordered = sorted(every, key=lambda g: (g["gap_h"] is None or (g["fte"] or 0) < MIN_FTE, g["gap_h"] or 0))
    comps = [table("t1", f"{_cap(what)}, por horas por debajo del objetivo", ordered, head, limit=40)]
    if cats:
        comps.append({
            "id": "t2", "type": "table", "title": f"Tiempo no cargable de {scope.label()} frente a Iberia ({period})",
            "columns": [scope.label(), "Iberia", "Diferencia"],
            "rows": [{"label": CATEGORY_NAMES.get(lab, lab), "values": {
                scope.label(): fact(mine, "%", pct(mine)), "Iberia": fact(ref, "%", pct(ref)), "Diferencia": fact(diff, "pp", pp(diff))}}
                for lab, mine, ref, diff in cats],
        })  # fmt: skip
    return result(
        md=md,
        understood=f"por qué está así {scope.label()} · {ctx['ptxt']}",
        components=comps,
        tools=[{"tool": "cargable.explain.why", "args": {"scope": scope.label(), "period": period}}],
        steps=[f"¿Dónde tengo los problemas de {_ref(scope)}?", f"¿Dónde se ha incrementado el cargable de {_ref(scope)}?", "¿Cómo vamos?"],
    )


def _breakdown(ctx: dict[str, Any]) -> dict[str, Any]:
    """«el cargable de X por Y»: the slice cut by one dimension, biggest first."""
    head, rows, what, scope, period = (ctx[k] for k in ("head", "rows", "what", "scope", "period"))
    ranked = [r for r in _real(rows) if r["var_pp_exact"] is not None]
    md = f"{head['label']} por {what} ({period}): chargeability total {pct(head['chg'])}, {pp(head['var_pp'])} frente al objetivo ({pct(head['goal'])}{_estimate(head)})."
    if len(ranked) == 1:  # con una sola fila, «la más baja y la más alta» serían la misma: se dice que no hay con qué comparar
        only = ranked[0]
        md += f" Solo hay una fila con objetivo, {only['label']} ({pp(only['var_pp'])}): no hay con qué compararla dentro de este recorte."
    elif ranked:
        lo, hi = min(ranked, key=lambda r: r["var_pp_exact"]), max(ranked, key=lambda r: r["var_pp_exact"])
        md += f" La más baja frente a su objetivo es {lo['label']} ({pp(lo['var_pp'])}); la más alta, {hi['label']} ({pp(hi['var_pp'])})."
    ordered = sorted(rows, key=lambda r: -(r["fte"] or 0))
    return result(
        md=md,
        understood=f"cargable de {scope.label()} por {what} · {ctx['ptxt']}",
        components=[table("t1", f"{head['label']} por {what}", ordered, head, limit=25)],
        tools=[{"tool": "cargable.explain.breakdown", "args": {"scope": scope.label(), "dim": what, "period": period}}],
        steps=[f"¿Dónde tengo los problemas de {_ref(scope)}?", f"¿Dónde se ha incrementado el cargable de {_ref(scope)}?", "¿Cómo vamos?"],
    )


# ----------------------------------------------------------------------------------------------------------- entry
def run(plan: Plan, load: StoredLoad, period: str, ptxt: str, repo: Any | None) -> dict[str, Any]:
    """The answer to a parsed question. ``plan.clarify`` options (an ambiguous name) come back as buttons, never a guess."""
    scope = plan.scope
    if plan.clarify:
        return result(
            md=f"«{plan.ambiguous}» puede ser más de una cosa. ¿A cuál te refieres?",
            understood=f"una pregunta sobre «{plan.ambiguous}», que tiene varios significados",
            components=[], tools=[], steps=[], outcome="clarify", clarify=plan.clarify,
        )  # fmt: skip
    sub = _sub(load.fact, scope)
    if sub[sub["period_type"] == period].empty:
        return result(md=f"No hay datos de {scope.label()} en este corte.", understood=f"{scope.label()}", components=[], tools=[],
                      steps=["¿Cómo vamos?"], outcome="clarify")
    head = _head(sub, load.goals, period, scope)
    rows, what = _rows(sub, load.goals, period, scope, plan.dim, head["fte"] or 0.0)
    ctx = {"head": head, "rows": rows, "what": what, "scope": scope, "period": period, "plan": plan, "load": load, "repo": repo, "ptxt": ptxt}
    handler = {"why": _why, "problems": _problems, "increase": _movement, "decrease": _movement}.get(plan.intent or "", _breakdown)
    return handler(ctx)
