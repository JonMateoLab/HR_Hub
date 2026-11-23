"""The report page (the portal's home): one selection of Iberia, filtered by country and/or Org Unit L3, as the executive
summary of the monthly e-mail shows it. Everything comes from ``views`` / ``kpis`` (the same aggregation, the same goals, the
same rows): nothing new is computed here, the data is only cut and arranged.

Selection rules
* no filter .......... all Iberia; the official targets apply to the root and to each service (L3) row
* L3 only ............ that service; the table below it lists its Org Unit L4 (people attached to the L3 itself: «(directos)»)
* country (± L3) ..... the official target does not exist for a country cut: every goal is the dynamic one (an ESTIMATE, «~»)
Hidden units (``hidden_units.yaml``) are never listed or offered as a filter.

The text summary is rule-based (no LLM): it only restates figures of the tables above it.

TRACE: spec §2.3, §2.9, §5
"""

from __future__ import annotations

from typing import Any

import pandas as pd

from app.cargable import views
from app.cargable.fmt import kusd, num, pct, pp
from app.cargable.kpis import CATEGORY_LABELS, aggregate, display_var_pp, with_effective_goal
from app.cargable.repo import StoredLoad

MIN_FTE_HIGHLIGHT = 10  # rows with fewer people are tables' business, not headlines (2 FTE at +32 pp says nothing)
TOP_N = 3


def _select(fact: pd.DataFrame, country: str | None, l3: str | None) -> pd.DataFrame:
    f = fact
    if country:
        f = f[f["country"] == country]
    if l3:
        f = f[f["l3"] == l3]
    return f


def _scope(country: str | None, l3: str | None) -> str:
    """Where an OFFICIAL target may apply: the root, one whole service, or nowhere (any country cut)."""
    if country:
        return "none"
    return "l3" if l3 else "total"


def _label(country: str | None, l3: str | None) -> str:
    return " · ".join(x for x in (l3, country) if x) or "Iberia"


def _total(sub: pd.DataFrame, goals: pd.DataFrame, period: str, scope: str, label: str) -> dict[str, Any]:
    r = views._scoped(sub, goals, period, scope)
    return views._row(label, r, float(r["fte"]) if pd.notna(r["fte"]) else None)


def _table(sub: pd.DataFrame, goals: pd.DataFrame, period: str, by: str, node_fte: float, *, official: bool = False) -> list[dict[str, Any]]:
    """Rows of ``sub`` grouped by one column, biggest first. ``official`` lets a row per service use its official target."""
    d = sub
    if by == "l4":  # people attached to the service itself have no L4
        d = d.assign(l4=d["l4"].where(d["l4"].notna(), views.DIRECT))
    elif by in ("level", "country", "mgmt_level", "job_family", "industry"):
        d = d.assign(**{by: d[by].where(d[by].notna(), views.NO_DATA)})
    keys = [by]
    if by == "l3" and not official:  # a country cut has no official target: a constant key switches it off
        d = d.assign(_g="x")
        keys = ["l3", "_g"]
    agg = with_effective_goal(aggregate(d, period, keys), goals, period, keys)
    hidden = views.hidden_units()
    rows = []
    for _, r in agg.iterrows():
        if by == "l3" and r["l3"] in hidden:
            continue
        rows.append(views._row(str(r[by]), r, node_fte, **{by: str(r[by])}))
    return sorted(rows, key=lambda x: -(x["fte"] or 0))


def _trend(loads: list[StoredLoad], period: str, country: str | None, l3: str | None) -> list[dict[str, Any]]:
    """Chargeability, goal and impact of the selection in every cut (oldest first). A cut where the selection has no hours is a gap."""
    scope = _scope(country, l3)
    points: list[dict[str, Any]] = []
    prev: float | None = None
    for ld in sorted(loads, key=lambda x: x.manifest["as_of"][0]):
        as_of = ld.manifest["as_of"][0]
        sub = _select(ld.fact, country, l3)
        d = sub[sub["period_type"] == period]
        if d.empty or not (d["std_hrs"].fillna(0).sum() > 0):
            points.append({"as_of": as_of, "load_id": ld.load_id, "chg": None, "goal": None, "goal_source": "none", "var_pp": None,
                           "var_vs_prev_cut_pp": None, "fte": None, "mon_var_kusd": None})
            prev = None
            continue
        r = views._scoped(sub, ld.goals, period, scope)
        chg = float(r["chg"]) if pd.notna(r["chg"]) else None
        points.append(views.clean({
            "as_of": as_of, "load_id": ld.load_id, "chg": chg, "goal": r["goal"], "goal_source": str(r["goal_source"]),
            "var_pp": r["var_goal_pp_display"], "fte": r["fte"], "mon_var_kusd": r["mon_var_kusd"],
            "var_vs_prev_cut_pp": None if prev is None or chg is None else float(display_var_pp(chg, prev)),
        }))
        prev = chg
    return points


def _highlight(rows: list[dict[str, Any]], sign: int) -> list[dict[str, Any]]:
    """The rows that matter most below (sign -1) or above (+1) their goal, by money, among rows big enough to headline."""
    ok = [r for r in rows if r["var_pp_exact"] is not None and (r["fte"] or 0) >= MIN_FTE_HIGHLIGHT and not r.get("direct")
          and r["label"] != views.DIRECT and r["var_pp_exact"] * sign > 0]
    return sorted(ok, key=lambda r: (r["mon_var_kusd"] or 0) * sign * -1)[:TOP_N]


def _names(rows: list[dict[str, Any]]) -> str:
    return "; ".join(f"{r['label']} ({num(r['fte'], 0)} FTE): {pp(r['var_pp'])}, {kusd(r['mon_var_kusd'])}" for r in rows)


def _summary(label: str, period: str, head: dict[str, Any], rows: list[dict[str, Any]], points: list[dict[str, Any]],
             load_id: str) -> list[dict[str, str]]:
    """Three short statements (position, below goal, above goal) built only from figures already on the page."""
    out: list[dict[str, str]] = []
    chg, goal, var = head["chg"], head["goal"], head["var_pp"]
    if chg is None:
        return [{"kind": "position", "title": "Posición global", "text": f"{label}: no hay horas disponibles para esta selección."}]
    rel = "sin objetivo con el que comparar"
    if var is not None and goal is not None:
        estimate = ", estimado" if head["goal_source"] == "dynamic" else ""  # only the dynamic goal is an estimate
        rel = ("en línea con el objetivo" if var == 0 else f"{num(abs(var))} pp {'por debajo del' if var < 0 else 'por encima del'} objetivo")
        rel += f" ({pct(goal)}{estimate})"
    text = f"{label}: la chargeability {period} es del {pct(chg)}, {rel}. Impacto monetizado: {kusd(head['mon_var_kusd'])}."
    idx = next((i for i, p in enumerate(points) if p["load_id"] == load_id), None)
    if idx is not None and points[idx]["var_vs_prev_cut_pp"] is not None:
        text += f" Frente al corte anterior: {pp(points[idx]['var_vs_prev_cut_pp'])}."
    valid = [p["chg"] for p in points if p["chg"] is not None]
    if idx is not None and points[idx]["chg"] is not None and len(valid) >= 3:
        if points[idx]["chg"] == max(valid):
            text += " Es la mejor lectura de los cortes disponibles."
        elif points[idx]["chg"] == min(valid):
            text += " Es la peor lectura de los cortes disponibles."
    out.append({"kind": "position", "title": "Posición global", "text": text})
    below, above = _highlight(rows, -1), _highlight(rows, +1)
    out.append({"kind": "below", "title": "Por debajo del objetivo", "text": _names(below) + "." if below else "Ninguna fila destacada por debajo del objetivo."})
    out.append({"kind": "above", "title": "Por encima del objetivo", "text": _names(above) + "." if above else "Ninguna fila destacada por encima del objetivo."})
    return out


def options(load: StoredLoad) -> dict[str, list[str]]:
    """What the filters offer: the countries of the cut and its visible services."""
    hidden = views.hidden_units()
    f = load.fact
    return {"countries": sorted(str(c) for c in f["country"].dropna().unique()),
            "l3": sorted(str(u) for u in f["l3"].dropna().unique() if u not in hidden)}


def report(load: StoredLoad, loads: list[StoredLoad], period: str, country: str | None = None, l3: str | None = None) -> dict[str, Any]:
    """The whole page for one cut (``load``), one period and an optional country / service. ``loads`` are every cut (the trend)."""
    views._check_period(period)
    opts = options(load)
    if country and country not in opts["countries"]:
        raise views.UnknownNode(f"Unknown country: {country!r}")
    if l3 and l3 not in opts["l3"]:
        raise views.UnknownNode(f"Unknown service: {l3!r}")
    sub = _select(load.fact, country, l3)
    if sub[sub["period_type"] == period].empty:
        raise views.UnknownNode("No data for that combination of filters")
    scope, label = _scope(country, l3), _label(country, l3)
    goals = load.goals

    headline = {p: _total(sub, goals, p, scope, f"Total {label}") for p in views.PERIODS}  # «Total Iberia» like every table's total row
    head = headline[period]
    node_fte = head["fte"] or 0.0
    by = "l4" if l3 else "l3"
    main_rows = _table(sub, goals, period, by, node_fte, official=not country)
    levels = _table(sub, goals, period, "level", node_fte)
    # the country table ignores the country filter (it is where you choose one): it follows the service filter only
    by_l3 = _select(load.fact, None, l3)
    country_total = _total(by_l3, goals, period, _scope(None, l3), f"Total {l3 or 'Iberia'}")
    countries = _table(by_l3, goals, period, "country", country_total["fte"] or 0.0)
    points = _trend(loads, period, country, l3)

    return views.clean({
        "load_id": load.load_id, "period": period, "as_of": load.manifest.get("as_of", [None])[0],
        "filters": {"country": country, "l3": l3, "options": opts},
        "label": label,
        "headline": headline,
        "main": {"kind": by, "title": f"Org Unit L4 de {l3}" if l3 else "Org Unit L3 (servicios)", "rows": main_rows, "total": head},
        "levels": {"title": "Nivel de gestión", "rows": levels, "total": head},
        "countries": {"title": "País", "rows": countries, "total": country_total},
        "trend": {"period": period, "points": points},
        "summary": _summary(label, period, head, main_rows, points, load.load_id),
        "category_labels": list(CATEGORY_LABELS.values()),
    })
