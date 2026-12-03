"""The report page (the portal's home): one selection of Iberia, filtered by country and/or Org Unit L3, as the executive
summary of the monthly e-mail shows it. Everything comes from ``views`` / ``kpis`` (the same aggregation, the same goals, the
same rows): nothing new is computed here, the data is only cut and arranged.

Selection rules
* no filter .......... all Iberia; the official targets apply to the root and to each service (L3) row
* L3 only ............ that service; the table below it lists its Org Unit L4 (people attached to the L3 itself: «(direct)»)
* L3 > L4 > L5 > L6 .. each filter narrows the selection and the table goes one level down: L4 selected lists its L5, L5 its L6,
                       L6 its L7. A level can only be chosen once the one above it is (L5 needs L4, L6 needs L5)
* L4 without L3 ...... the one exception to that chain (only while nothing deeper is chosen; with an L5 the table lists its L6): the table lists the Org Unit L3 that contain that L4 (the L4 name may be
                       under several services)
* a node with nothing below it (89 of the 143 L5 of the real cut): the table would only hold «(direct)», so it lists the node among
                       its siblings instead (the level it belongs to, inside its parent), marks it, and says it has no level below
* country (± org) .... the official target does not exist for a country cut: every goal is the dynamic one (an ESTIMATE, «~»);
                       the same for anything below an L3: the official target exists for Iberia and for each L3 only
Hidden units (``hidden_units.yaml``) are never listed or offered as a filter.

The text summary is rule-based (no LLM): it only restates figures of the tables above it.

TRACE: spec §2.3, §2.9, §5
"""

from __future__ import annotations

from typing import Any

import pandas as pd

from app.cargable import views
from app.cargable.fmt import kusd, num, pct, pp
from app.cargable.ingest import value_rank
from app.cargable.kpis import CATEGORY_LABELS, aggregate, base_hours, display_var_pp, with_effective_goal
from app.cargable.repo import StoredLoad

MIN_FTE_HIGHLIGHT = 10  # rows with fewer people are tables' business, not headlines (2 FTE at +32 pp says nothing)
TOP_N = 3
ORG_FILTERS = ("l3", "l4", "l5", "l6")  # the Org Unit levels that can be filtered, top down
# Los dos ESCALAFONES por los que se puede cortar, de mas ancho a mas fino: el grupo y el career level del propio dato
# (ADR-0054). Van juntos en un diccionario, como las unidades, para que anadir uno no sea anadir un parametro a quince
# funciones. El orden de este tuple es el orden en que se leen y en que se nombran.
LEVEL_FILTERS = ("level", "mgmt_level")
NEXT_LEVEL = {"l3": "l4", "l4": "l5", "l5": "l6", "l6": "l7"}  # the level the table lists below a filter
# El orden de los dos escalafones (Management Level Group y Management Level) sale de ``ingest.value_rank``: no hay
# ninguna lista escrita a mano aqui (ADR-0045).


def _lev(level: str | None = None, mgmt_level: str | None = None) -> dict[str, str]:
    """Los escalafones puestos, en el orden en que se leen: primero el grupo, despues el career level."""
    return {k: v for k, v in (("level", level), ("mgmt_level", mgmt_level)) if v}


def _but(lev: dict[str, str], key: str) -> dict[str, str]:
    """El corte por escalafon sin uno de los dos: la tabla donde ESCOGES un nivel no puede venir ya filtrada por el."""
    return {k: v for k, v in lev.items() if k != key}


def _select(fact: pd.DataFrame, country: str | None, org: dict[str, str], lev: dict[str, str] | None = None) -> pd.DataFrame:
    f = fact
    if country:
        f = f[f["country"] == country]
    for key, value in (lev or {}).items():  # Management Level Group y/o Management Level
        f = f[f[key] == value]
    if org and "l3" not in org:  # an L4 chosen on its own may sit under a hidden unit: never include those people
        f = f[~f["l3"].isin(views.hidden_units())]
    for key, value in org.items():
        f = f[f[key] == value]
    return f


def _scope(country: str | None, org: dict[str, str], lev: dict[str, str] | None = None) -> str:
    """Where an OFFICIAL target may apply: the root, one whole service, or nowhere (a country or level cut, or anything below an L3)."""
    if country or lev:
        return "none"
    if not org:
        return "total"
    return "l3" if set(org) == {"l3"} else "none"


def _path(org: dict[str, str]) -> str:
    return views.SEP.join(org[k] for k in ORG_FILTERS if k in org)


def _label(country: str | None, org: dict[str, str], lev: dict[str, str] | None = None) -> str:
    return " · ".join(x for x in (_path(org), country, *(lev or {}).values()) if x) or "Iberia"


def _total(sub: pd.DataFrame, goals: pd.DataFrame, period: str, scope: str, label: str,
           base_hrs: float | None = None) -> dict[str, Any]:
    r = views._scoped(sub, goals, period, scope)
    return views._row(label, r, float(r["fte"]) if pd.notna(r["fte"]) else None, base_hrs)


def _table(sub: pd.DataFrame, goals: pd.DataFrame, period: str, by: str, node_fte: float, *, official: bool = False,
           keep: str | None = None, base_hrs: float | None = None) -> list[dict[str, Any]]:
    """Rows of ``sub`` grouped by one column, biggest first. ``official`` lets a row per service use its official target;
    ``keep`` is the row that is never dropped for being empty (the selected one). ``base_hrs`` is the whole cut's available
    hours, the fixed yardstick every ``impact_pp`` divides by (ADR-0057)."""
    d = sub
    if by in ("l4", "l5", "l6", "l7"):  # people attached to the node itself have no child at this level
        d = d.assign(**{by: d[by].where(d[by].notna(), views.DIRECT)})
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
        rows.append(views._row(str(r[by]), r, node_fte, base_hrs, **{by: str(r[by])}))
    # un escalafon va por senioridad, lo demas por tamano (ADR-0045); las filas vacias no llegan a la pantalla
    return views.sort_rows(views.drop_empty(rows, keep), by)


def _adds_up(table: dict[str, Any]) -> dict[str, Any]:
    """Annotate a table with how its rows add up to its total, in impact points.

    With the denominator fixed (``kpis.base_hours``) the impacts of the rows add up to the impact of their total WHENEVER
    both sides measure against the same target. They do not always: a service row carries its OFFICIAL target while
    Iberia carries its own, and the two are not the same number (spec §2.3). What is left over is therefore a fact about
    the TARGETS, not about the arithmetic, and it is published instead of being quietly absorbed into a row: ``residual_pp``
    is zero wherever the goals agree, and where it is not, the screen says so.
    """
    rows = [r for r in table["rows"] if r.get("impact_pp") is not None and r["label"] != views.DIRECT]
    total = (table.get("total") or {}).get("impact_pp")
    if not rows or total is None:
        return table
    rows_sum = sum(r["impact_pp"] for r in rows)
    # el resto solo puede venir de los objetivos: no de la fuente del objetivo (dos filas «official» pueden llevar
    # numeros distintos), sino del numero en si. Se compara el de cada fila con el de la cabecera.
    goal = (table.get("total") or {}).get("goal")
    mixed = goal is None or any(r.get("goal") is None or abs(float(r["goal"]) - float(goal)) > 1e-9 for r in rows)
    return {**table, "adds_up": {
        "rows_sum_pp": rows_sum,
        "total_pp": total,
        "residual_pp": total - rows_sum,
        "mixed_goals": mixed,  # las filas y su cabecera no miden contra el mismo objetivo (spec §2.3)
    }}


def _trend(loads: list[StoredLoad], period: str, country: str | None, org: dict[str, str], lev: dict[str, str] | None = None) -> list[dict[str, Any]]:
    """Chargeability, goal and impact of the selection in every cut (oldest first). A cut where the selection has no hours is a gap."""
    scope = _scope(country, org, lev)
    points: list[dict[str, Any]] = []
    prev: float | None = None
    for ld in sorted(loads, key=lambda x: x.manifest["as_of"][0]):
        as_of = ld.manifest["as_of"][0]
        sub = _select(ld.fact, country, org, lev)
        d = sub[sub["period_type"] == period]
        if d.empty or not (d["std_hrs"].fillna(0).sum() > 0):
            points.append({"as_of": as_of, "load_id": ld.load_id, "chg": None, "goal": None, "goal_source": "none", "var_pp": None,
                           "var_vs_prev_cut_pp": None, "fte": None, "mon_var_kusd": None, "categories": None})
            prev = None
            continue
        r = views._scoped(sub, ld.goals, period, scope)
        chg = float(r["chg"]) if pd.notna(r["chg"]) else None
        points.append(views.clean({
            "as_of": as_of, "load_id": ld.load_id, "chg": chg, "goal": r["goal"], "goal_source": str(r["goal_source"]),
            "var_pp": r["var_goal_pp_display"], "fte": r["fte"], "mon_var_kusd": r["mon_var_kusd"],
            "var_vs_prev_cut_pp": None if prev is None or chg is None else float(display_var_pp(chg, prev)),
            "categories": {lab: r[f"pct_{lab}"] for lab in CATEGORY_LABELS.values()},
        }))
        prev = chg
    return points


def _highlight(rows: list[dict[str, Any]], sign: int) -> list[dict[str, Any]]:
    """The rows that matter most below (sign -1) or above (+1) their goal, by money, among rows big enough to headline."""
    ok = [r for r in rows if r["var_pp_exact"] is not None and (r["fte"] or 0) >= MIN_FTE_HIGHLIGHT and not r.get("direct")
          and r["label"] != views.DIRECT and r["var_pp_exact"] * sign > 0]
    return sorted(ok, key=lambda r: (r["mon_var_kusd"] or 0) * sign * -1)[:TOP_N]


def _names(rows: list[dict[str, Any]]) -> list[str]:
    """Una fila destacada por punto, no las tres seguidas en un renglon: el ojo busca un nombre, no lee una frase."""
    return [f"{r['label']} ({num(r['fte'], 0)} FTE): {pp(r['var_pp'])}, {kusd(r['mon_var_kusd'])}" for r in rows]


def _summary(label: str, period: str, head: dict[str, Any], rows: list[dict[str, Any]], points: list[dict[str, Any]],
             load_id: str) -> list[dict[str, Any]]:
    """Three short statements (position, below goal, above goal) built only from figures already on the page.

    Each one is a lead sentence (``text``) and its own points (``points``): the position used to be a single run-on
    line with the target, the money, the previous cut and the record all glued together, and the two lists of rows
    were three names separated by semicolons. Nothing is calculated here that is not already in a table above.
    """
    out: list[dict[str, Any]] = []
    chg, goal, var = head["chg"], head["goal"], head["var_pp"]
    if chg is None:
        return [{"kind": "position", "title": "Overall position", "points": [],
                 "text": f"{label}: there are no available hours for this selection."}]
    rel = "no target to compare with"
    if var is not None and goal is not None:
        estimate = ", estimate" if head["goal_source"] == "dynamic" else ""  # only the dynamic goal is an estimate
        rel = ("in line with the target" if var == 0 else f"{num(abs(var))} pp {'below' if var < 0 else 'above'} the target")
        rel += f" ({pct(goal)}{estimate})"
    text = f"{label}: the {period} chargeability is {pct(chg)}, {rel}."
    bullets = [f"Monetized impact: {kusd(head['mon_var_kusd'])}."]
    idx = next((i for i, p in enumerate(points) if p["load_id"] == load_id), None)
    if idx is not None and points[idx]["var_vs_prev_cut_pp"] is not None:
        bullets.append(f"Against the previous cut: {pp(points[idx]['var_vs_prev_cut_pp'])}.")
    valid = [p["chg"] for p in points if p["chg"] is not None]
    if idx is not None and points[idx]["chg"] is not None and len(valid) >= 3:
        if points[idx]["chg"] == max(valid):
            bullets.append(f"It is the best reading of the {len(valid)} cuts available.")
        elif points[idx]["chg"] == min(valid):
            bullets.append(f"It is the worst reading of the {len(valid)} cuts available.")
    out.append({"kind": "position", "title": "Overall position", "text": text, "points": bullets})
    below, above = _highlight(rows, -1), _highlight(rows, +1)
    out.append({"kind": "below", "title": "Below target",
                "text": "" if below else "No highlighted row is below its target.", "points": _names(below)})
    out.append({"kind": "above", "title": "Above target",
                "text": "" if above else "No highlighted row is above its target.", "points": _names(above)})
    return out


def _siblings(load: StoredLoad, period: str, country: str | None, org: dict[str, str], below: str, goals: pd.DataFrame,
              lev: dict[str, str] | None = None, base_hrs: float | None = None) -> dict[str, Any] | None:
    """The table for a selection with nothing below it: the selected node together with its siblings (the same level, inside the
    same parent), whose total is the parent's. ``selected`` says which row is the one chosen and ``below`` which level is empty."""
    deepest = [k for k in ORG_FILTERS if k in org][-1]
    parent = {k: v for k, v in org.items() if k != deepest}
    sub = _select(load.fact, country, parent, lev)
    if sub[sub["period_type"] == period].empty:
        return None
    parent_label = _label(country, parent, lev)
    total = _total(sub, goals, period, _scope(country, parent, lev), f"Total {parent_label}", base_hrs)
    rows = _table(sub, goals, period, deepest, total["fte"] or 0.0,
                  official=deepest == "l3" and not country and not parent and not lev, keep=org[deepest], base_hrs=base_hrs)
    title = f"Org Unit {deepest.upper()} of {_path(parent)}" if parent else "Org Unit L3 (services)"
    return {"kind": deepest, "title": title, "rows": rows, "total": total, "leaf": True, "selected": org[deepest], "below": below}


def options(load: StoredLoad, org: dict[str, str] | None = None, level: str | None = None) -> dict[str, list[str]]:
    """What the filters offer: the countries of the cut and its visible services, then each Org Unit level inside what is already
    chosen above it (L4 inside the L3 if there is one, L5 inside the L4, L6 inside the L5). A level whose parent is not chosen
    offers nothing, except L4, which can be chosen on its own.

    Los dos escalafones salen por SENIORIDAD, no por el alfabeto (``value_rank``, ADR-0045), y el career level se ofrece
    dentro del grupo que ya este elegido: con «Manager» puesto, el unico CL que queda es el 7 (ADR-0054)."""
    org = org or {}
    hidden = views.hidden_units()
    # un nodo sin nadie y sin horas en NINGUN periodo no se ofrece: elegirlo solo lleva a una pantalla en blanco (ADR-0053)
    f = load.fact
    f = f[f[["fte", "std_hrs", "chg_hrs"]].fillna(0).ne(0).any(axis=1)]
    visible = f[f["l3"].notna() & ~f["l3"].isin(hidden)]

    def names(frame: pd.DataFrame, col: str) -> list[str]:
        return sorted(str(u) for u in frame[col].dropna().unique())

    in_org = _select(visible, None, org)
    by_rank = lambda dim, xs: sorted(xs, key=lambda n: (value_rank(dim, n), n))  # noqa: E731
    out = {
        "countries": sorted(str(c) for c in f["country"].dropna().unique()),
        "l3": names(visible, "l3"),
        "levels": by_rank("level", names(in_org, "level")),
        "mgmt_levels": by_rank("mgmt_level", names(_select(in_org, None, {}, _lev(level)), "mgmt_level")),
    }
    sel = visible[visible["l3"] == org["l3"]] if "l3" in org else visible
    out["l4"] = names(sel, "l4")
    for parent, child in (("l4", "l5"), ("l5", "l6")):
        if parent in org:
            sel = sel[sel[parent] == org[parent]]
            out[child] = names(sel, child)
        else:
            out[child] = []
            sel = sel.iloc[0:0]
    return out


def report(load: StoredLoad, loads: list[StoredLoad], period: str, country: str | None = None, l3: str | None = None,
           l4: str | None = None, l5: str | None = None, l6: str | None = None, level: str | None = None,
           mgmt_level: str | None = None) -> dict[str, Any]:
    """The whole page for one cut (``load``), one period and an optional country, Org Unit L3 > L4 > L5 > L6, Management Level
    Group and Management Level selection. ``loads`` are every cut (the trend)."""
    views._check_period(period)
    org = {k: v for k, v in zip(ORG_FILTERS, (l3, l4, l5, l6), strict=True) if v}
    for child, parent in (("l5", "l4"), ("l6", "l5")):
        if child in org and parent not in org:
            raise views.UnknownNode(f"Org Unit {child.upper()} can only be chosen after Org Unit {parent.upper()}")
    lev = _lev(level, mgmt_level)
    opts = options(load, org, level)
    if country and country not in opts["countries"]:
        raise views.UnknownNode(f"Unknown country: {country!r}")
    for key, value in org.items():
        if value not in opts[key]:
            raise views.UnknownNode(f"Unknown Org Unit {key.upper()}: {value!r}")
    if level and level not in opts["levels"]:
        raise views.UnknownNode(f"Unknown Management Level Group: {level!r}")
    if mgmt_level and mgmt_level not in opts["mgmt_levels"]:  # tambien si esta fuera del grupo elegido
        raise views.UnknownNode(f"Unknown Management Level: {mgmt_level!r}")
    sub = _select(load.fact, country, org, lev)
    if sub[sub["period_type"] == period].empty:
        raise views.UnknownNode("No data for that combination of filters")
    scope, label = _scope(country, org, lev), _label(country, org, lev)
    goals = load.goals

    # «Total Iberia» like every table's total row. The two periods of the source are always there (the page shows both
    # as headline tiles) plus, when the year to date is what is being read, its own (ADR-0052).
    # El patron de medida de los impactos: las horas disponibles del CORTE ENTERO, no de la seleccion. Se calcula una vez
    # por periodo y viaja a cada tabla, que es lo que hace que las filas sumen su cabecera y los servicios sumen Iberia.
    bases = {p: base_hours(load.fact, p) for p in dict.fromkeys([*views.PERIODS, period])}
    base = bases[period]
    headline = {p: _total(sub, goals, p, scope, f"Total {label}", bases[p]) for p in dict.fromkeys([*views.PERIODS, period])}
    head = headline[period]
    node_fte = head["fte"] or 0.0
    if not org:
        by, title = "l3", "Org Unit L3 (services)"
    elif set(org) == {"l4"}:  # an L4 on its own: which services hold it (the only case where the table goes UP a level)
        by, title = "l3", f"Org Unit L3 (services) with {org['l4']}"
    else:
        deepest = [k for k in ORG_FILTERS if k in org][-1]
        by = NEXT_LEVEL[deepest]
        title = f"Org Unit {by.upper()} of {_path(org)}"
    main_rows = _table(sub, goals, period, by, node_fte, official=not country and not org and not lev, base_hrs=base)
    main: dict[str, Any] = {"kind": by, "title": title, "rows": main_rows, "total": head}
    if org and not [r for r in main_rows if r["label"] != views.DIRECT]:
        main = _siblings(load, period, country, org, by, goals, lev, base) or main
    # the level table ignores the level filter and the country table the country filter (they are where you choose one);
    # un career level puesto SI se mantiene en la tabla de grupos: es un corte mas fino dentro de ella
    no_level = _but(lev, "level")
    sub_levels = _select(load.fact, country, org, no_level)
    levels_total = _total(sub_levels, goals, period, _scope(country, org, no_level), f"Total {_label(country, org, no_level)}", base)
    levels = _table(sub_levels, goals, period, "level", levels_total["fte"] or 0.0, base_hrs=base)
    by_org = _select(load.fact, None, org, lev)
    country_total = _total(by_org, goals, period, _scope(None, org, lev), f"Total {_label(None, org, lev)}", base)
    countries = _table(by_org, goals, period, "country", country_total["fte"] or 0.0, base_hrs=base)
    points = _trend(loads, period, country, org, lev)

    return views.clean({
        "load_id": load.load_id, "period": period, "as_of": load.manifest.get("as_of", [None])[0],
        "filters": {"country": country, "l3": l3, "l4": l4, "l5": l5, "l6": l6, "level": level,
                    "mgmt_level": mgmt_level, "options": opts},
        "label": label,
        "headline": headline,
        "head": head,  # the period being read, so no screen has to pick it out of `headline` itself
        # the yardstick every impact_pp divides by: the whole cut's hours, so the screen can say what 1 pp is worth
        "impact_base_hrs": None if base != base else base,  # NaN -> None
        "main": _adds_up(main),
        "levels": _adds_up({"title": "Level group", "rows": levels, "total": levels_total}),
        "countries": _adds_up({"title": "Country", "rows": countries, "total": country_total}),
        "trend": {"period": period, "points": points},
        "summary": _summary(label, period, head, main_rows, points, load.load_id),
        "category_labels": list(CATEGORY_LABELS.values()),
    })


# ---- Focus: the meeting walk-through of one selection ------------------------------------------------------------------------
FOCUS_DIMS = {  # table dimension -> (column of the fact, title)
    "level": ("level", "Management Level Group"),
    "country": ("country", "Country"),
    "mgmt_level": ("mgmt_level", "Management Level"),
    "job_family": ("job_family", "Job Family Group"),
    "industry": ("industry", "Industry"),
}
TOP_RANK = 5


def _ranking(rows: list[dict[str, Any]], key: str) -> list[dict[str, Any]]:
    """The rows furthest below target by one measure (most negative first); rows without that measure do not take part."""
    ok = [r for r in rows if r.get(key) is not None]
    return [{"label": r["label"], "value": r[key], "fte": r["fte"]} for r in sorted(ok, key=lambda r: r[key])[:TOP_RANK]]


def focus(load: StoredLoad, loads: list[StoredLoad], period: str, country: str | None = None, l3: str | None = None,
         l4: str | None = None, l5: str | None = None, l6: str | None = None, level: str | None = None, by: str = "org",
         mgmt_level: str | None = None) -> dict[str, Any]:
    """One selection as a meeting reads it: where its hours go, who is worst by which measure, the gross and net deficit, and the
    rows by the chosen dimension (the Org Unit level below the selection by default). Every figure is one of the report's own."""
    if by != "org" and by not in FOCUS_DIMS:
        raise views.UnknownNode(f"Unknown view: {by!r}")
    rep = report(load, loads, period, country, l3, l4, l5, l6, level, mgmt_level)
    org = {k: v for k, v in zip(ORG_FILTERS, (l3, l4, l5, l6), strict=True) if v}
    lev = _lev(level, mgmt_level)
    # La pestana de un escalafon SI llega filtrada por el: sus filas tienen que sumar el total de la seleccion, que es
    # el de la cabecera. Un escalafon se escoge desde la pestana cuando aun no hay filtro, o desde la columna izquierda.
    sub = _select(load.fact, country, org, lev)
    head = rep["headline"][period]
    if by == "org":
        table = {**rep["main"]}
    else:
        col, title = FOCUS_DIMS[by]
        base = base_hours(load.fact, period)
        table = {"kind": by, "title": f"{title} of {rep['label']}",
                 "rows": _table(sub, load.goals, period, col, head["fte"] or 0.0, base_hrs=base), "total": head}
    # deficit_h e impact_pp vienen ya de ``views._row``: no se recalculan aqui (un punto de calculo por cantidad)
    real = [r for r in table["rows"] if r["label"] != views.DIRECT and not r["label"].startswith("(")]

    d = sub[sub["period_type"] == period]
    std = float(d["std_hrs"].fillna(0).sum())
    absence = float(d["absence_hrs"].fillna(0).sum())
    su_share = (head.get("categories") or {}).get("S&U")
    below = [r["deficit_h"] for r in real if r["deficit_h"] is not None and r["deficit_h"] < 0]
    above = [r["deficit_h"] for r in real if r["deficit_h"] is not None and r["deficit_h"] > 0]
    gross = sum(below)
    levels = rep["levels"]
    return views.clean({
        "load_id": rep["load_id"], "period": period, "as_of": rep["as_of"], "filters": rep["filters"], "label": rep["label"],
        "headline": head,
        "hours": {
            "categories": head.get("categories"),
            "unassigned_fte": None if su_share is None or head["fte"] is None else su_share * head["fte"],  # S&U hours as people
            "absence_share": absence / std if std > 0 else None,  # of the available hours; absence sits OUTSIDE that base
            "absence_hrs": absence, "std_hrs": std,
        },
        "rankings": {"deficit_h": _ranking(real, "deficit_h"), "gap_pp": _ranking(real, "var_pp_exact"), "mon_var_kusd": _ranking(real, "mon_var_kusd")},
        "gross_net": {
            "below_h": gross, "above_h": sum(above), "net_h": gross + sum(above), "n_below": len(below), "n_above": len(above),
            "hidden_share": (sum(above) / -gross) if gross < 0 else None,  # how much of the shortfall the rows above target cover
        },
        "table": table,
        "levels": levels,
        "tabs": [{"key": "org", "label": "Org Unit"}, *({"key": k, "label": v[1]} for k, v in FOCUS_DIMS.items())],
    })


def evolution_for(loads: list[StoredLoad], period: str, country: str | None = None, l3: str | None = None, l4: str | None = None,
                  l5: str | None = None, l6: str | None = None, level: str | None = None,
                  mgmt_level: str | None = None) -> dict[str, Any]:
    """The evolution page for a selection: the selection's own line per cut and one line per child (the Org Unit level below the
    selection: services with no filter), in the same shape as ``views.evolution`` (so the page does not care which one it got)."""
    views._check_period(period)
    if not loads:
        raise views.UnknownNode("no cuts available")
    org = {k: v for k, v in zip(ORG_FILTERS, (l3, l4, l5, l6), strict=True) if v}
    loads = sorted(loads, key=lambda ld: ld.manifest["as_of"][0])
    lev = _lev(level, mgmt_level)
    scope = _scope(country, org, lev)
    cuts = [ld.manifest["as_of"][0] for ld in loads]
    if not org or set(org) == {"l4"}:
        by = "l3"
    else:
        by = NEXT_LEVEL[[k for k in ORG_FILTERS if k in org][-1]]
    points: list[dict[str, Any]] = []
    children: dict[str, dict[str, dict[str, Any]]] = {}
    prev: float | None = None
    prev_child: dict[str, float | None] = {}
    empty = {"fte": None, "chg": None, "goal": None, "goal_source": "none", "var_pp": None, "mon_var_kusd": None, "prev_cut_chg": None, "var_vs_prev_cut_pp": None}
    for ld in loads:
        as_of = ld.manifest["as_of"][0]
        sub = _select(ld.fact, country, org, lev)
        d = sub[sub["period_type"] == period]
        if d.empty or not (d["std_hrs"].fillna(0).sum() > 0):
            points.append({**empty, "as_of": as_of, "load_id": ld.load_id, "var_pp_exact": None, "categories": {lab: None for lab in CATEGORY_LABELS.values()}})
            prev = None
            continue
        t = views._scoped(sub, ld.goals, period, scope)
        chg = float(t["chg"]) if pd.notna(t["chg"]) else None
        points.append(views.clean({
            "as_of": as_of, "load_id": ld.load_id, "fte": t["fte"], "chg": chg, "goal": t["goal"], "goal_source": str(t["goal_source"]),
            "var_pp": t["var_goal_pp_display"], "var_pp_exact": t["var_goal_pp"], "mon_var_kusd": t["mon_var_kusd"], "prev_cut_chg": prev,
            "var_vs_prev_cut_pp": None if prev is None or chg is None else float(display_var_pp(chg, prev)),
            "categories": {lab: t[f"pct_{lab}"] for lab in CATEGORY_LABELS.values()},
        }))
        prev = chg
        for r in _table(sub, ld.goals, period, by, float(t["fte"]) if pd.notna(t["fte"]) else 0.0, official=not country and not org and not level):
            if r["label"] == views.DIRECT:
                continue
            c, p = r["chg"], prev_child.get(r["label"])
            children.setdefault(r["label"], {})[as_of] = {
                "as_of": as_of, "fte": r["fte"], "chg": c, "goal": r["goal"], "goal_source": r["goal_source"], "var_pp": r["var_pp"],
                "mon_var_kusd": r["mon_var_kusd"], "prev_cut_chg": p,
                "var_vs_prev_cut_pp": None if p is None or c is None else float(display_var_pp(c, p)),
            }
            prev_child[r["label"]] = c
    services = {name: [by_cut.get(c, {**empty, "as_of": c}) for c in cuts] for name, by_cut in children.items()}  # aligned to the cuts
    return views.clean({"period": period, "cuts": cuts, "points": points, "services": services, "kind": by, "label": _label(country, org, lev)})


# ---- Hours: where the hours of one non-chargeable category are -------------------------------------------------------------
HOURS_CATS = {  # value of ``cat`` -> (hours column of the fact, name)
    "BD": ("bd_hrs", "Business development (BD)"),
    "MD&I": ("mdi_hrs", "Marketing, development and innovation (MD&I)"),
    "M&O": ("mo_hrs", "Management and operations (M&O)"),
    "S&U": ("susp_hrs", "Suspended and unassigned (S&U)"),
    "PD&R": ("pdr_hrs", "Professional development and recruiting (PD&R)"),
    "Absence": ("absence_hrs", "Absence"),  # outside the base of available hours, shown against it all the same
}
HOURS_DIMS = (  # the cuts of the page after the Org Unit one: (key in the answer, column of the fact, title)
    ("level", "level", "Management Level Group"),
    ("mgmt_level", "mgmt_level", "Management Level"),
    ("country", "country", "Country"),
    ("job_family", "job_family", "Job Family Group"),
    ("industry", "industry", "Industry"),
)


def _hours_rows(d: pd.DataFrame, key: str, col: str, total_cat: float, *, fill: str, skip: frozenset[str] = frozenset()) -> list[dict[str, Any]]:
    """Rows of one cut: the category's hours (where the volume is, and its share of the selection's) and their weight on the row's own
    available hours (how much of what each one has goes there). They are not the same question."""
    g = d.assign(_k=d[key].where(d[key].notna(), fill)).groupby("_k").agg(fte=("fte", "sum"), std=("std_hrs", "sum"), h=(col, "sum"))
    rows = [
        {"label": str(k), "fte": float(r["fte"]), "hours": float(r["h"]), "share": float(r["h"]) / total_cat if total_cat > 0 else None,
         "weight": float(r["h"]) / float(r["std"]) if r["std"] > 0 else None}
        for k, r in g.iterrows() if str(k) not in skip
    ]
    # un escalafon va por senioridad, lo demas por volumen (ADR-0045)
    return views.sort_rows(views.drop_empty(rows), key, key="hours")


def hours(load: StoredLoad, loads: list[StoredLoad], period: str, cat: str, country: str | None = None, l3: str | None = None,
          l4: str | None = None, l5: str | None = None, l6: str | None = None, level: str | None = None,
          mgmt_level: str | None = None) -> dict[str, Any]:
    """Where the hours of ONE non-chargeable category (BD, MD&I, M&O, S&U, PD&R or Absence) are, for the selection: what it has been
    doing cut by cut and, by Org Unit, Management Level Group, Management Level, country, job family and industry, where the volume is
    and how much it weighs inside each row."""
    if cat not in HOURS_CATS:
        raise views.UnknownNode(f"Unknown category: {cat!r}")
    col, name = HOURS_CATS[cat]
    rep = report(load, loads, period, country, l3, l4, l5, l6, level, mgmt_level)  # validates the selection and names it
    org = {k: v for k, v in zip(ORG_FILTERS, (l3, l4, l5, l6), strict=True) if v}
    lev = _lev(level, mgmt_level)
    sub = _select(load.fact, country, org, lev)
    d = sub[sub["period_type"] == period]
    total_cat, total_std = float(d[col].fillna(0).sum()), float(d["std_hrs"].fillna(0).sum())
    if not org or set(org) == {"l4"}:
        by, title = "l3", "Org Unit L3 (services)"
    else:
        by = NEXT_LEVEL[[k for k in ORG_FILTERS if k in org][-1]]
        title = f"Org Unit {by.upper()} of {_path(org)}"
    tables = [{"key": "org", "title": title, "kind": by,
               "rows": _hours_rows(d, by, col, total_cat, fill=views.DIRECT, skip=views.hidden_units() if by == "l3" else frozenset())}]
    tables += [{"key": k, "title": t, "kind": k, "rows": _hours_rows(d, c, col, total_cat, fill=views.NO_DATA)} for k, c, t in HOURS_DIMS]
    trend = []
    for ld in sorted(loads, key=lambda x: x.manifest["as_of"][0]):
        dd = _select(ld.fact, country, org, lev)
        dd = dd[dd["period_type"] == period]
        std = float(dd["std_hrs"].fillna(0).sum())
        h = float(dd[col].fillna(0).sum())
        trend.append({"as_of": ld.manifest["as_of"][0], "hours": h if std > 0 else None, "share": h / std if std > 0 else None})
    return views.clean({
        "load_id": rep["load_id"], "period": period, "as_of": rep["as_of"], "filters": rep["filters"], "label": rep["label"],
        "category": {"key": cat, "name": name},
        "hours": total_cat, "share": total_cat / total_std if total_std > 0 else None, "std_hrs": total_std, "fte": rep["headline"][period]["fte"],
        "trend": trend,
        "tables": tables,
        "categories": [{"key": k, "name": v[1]} for k, v in HOURS_CATS.items()],
    })


# ---- Analysis: what a single photo does not say (all the published cuts at once) ---------------------------------------------
MIN_FTE = 30        # nodes with fewer people are left out: a couple of absences move several points there
BELOW_PP = -1.0     # «below the target» is a gap worse than this, in pp
TREND_PP = 1.0      # a move of this many pp between the first and the last two cuts is an improvement / a worsening
REVIEW_ROWS = 15
_ANALYSIS_CACHE: dict[tuple, dict[str, Any]] = {}


def _below_levels(org: dict[str, str]) -> tuple[str, str | None]:
    """The two Org Unit levels the analysis reads below a selection: services and units with no filter."""
    if not org:
        return "l3", "l4"
    if set(org) == {"l4"}:  # an L4 on its own: the services that hold it, nothing finer
        return "l3", None
    first = NEXT_LEVEL[[k for k in ORG_FILTERS if k in org][-1]]
    return first, NEXT_LEVEL.get(first)


def _std(xs: list[float]) -> float | None:
    """Sample standard deviation (None with fewer than two values)."""
    if len(xs) < 2:
        return None
    m = sum(xs) / len(xs)
    return (sum((x - m) ** 2 for x in xs) / (len(xs) - 1)) ** 0.5


def _node_rows(loads: list[StoredLoad], period: str, country: str | None, org: dict[str, str], lev: dict[str, str],
               by1: str, by2: str | None) -> tuple[list[str], dict[tuple[str, ...], dict[str, dict[str, Any]]]]:
    """Every node of the two levels below the selection, cut by cut: ``nodes[path][as_of]`` is the row the report would show."""
    loads = sorted(loads, key=lambda ld: ld.manifest["as_of"][0])
    nodes: dict[tuple[str, ...], dict[str, dict[str, Any]]] = {}
    official = not country and not org and not lev
    for ld in loads:
        as_of = ld.manifest["as_of"][0]
        sub = _select(ld.fact, country, org, lev)
        if sub[sub["period_type"] == period].empty:
            continue
        base = base_hours(ld.fact, period)  # cada corte tiene su propio patron de medida
        for r1 in _table(sub, ld.goals, period, by1, 1.0, official=official, base_hrs=base):
            if r1["label"] == views.DIRECT:
                continue
            nodes.setdefault((r1["label"],), {})[as_of] = r1
            if by2:
                for r2 in _table(sub[sub[by1] == r1["label"]], ld.goals, period, by2, 1.0, base_hrs=base):
                    if r2["label"] != views.DIRECT:
                        nodes.setdefault((r1["label"], r2["label"]), {})[as_of] = r2
    return [ld.manifest["as_of"][0] for ld in loads], nodes


def _gap(r: dict[str, Any] | None) -> float | None:
    """The exact gap against the target, in pp (the page rounds it to one decimal for display)."""
    return None if r is None else r.get("var_pp_exact")


def analysis(loads: list[StoredLoad], period: str, country: str | None = None, l3: str | None = None, l4: str | None = None,
             l5: str | None = None, l6: str | None = None, level: str | None = None,
             mgmt_level: str | None = None) -> dict[str, Any]:
    """What one photo does not say, for the selection of the filters, over EVERY published cut: whom to review first (deficit hours
    sustained over the cuts), whether each node is chronic or recent, whether the move of the total is rate or mix, and what a healthy
    aggregate hides. Every figure is a row of the report's own tables, cut by cut."""
    views._check_period(period)
    if not loads:
        raise views.UnknownNode("no cuts available")
    key = (tuple(sorted(ld.load_id for ld in loads)), period, country, l3, l4, l5, l6, level, mgmt_level)
    if key in _ANALYSIS_CACHE:
        return _ANALYSIS_CACHE[key]
    org = {k: v for k, v in zip(ORG_FILTERS, (l3, l4, l5, l6), strict=True) if v}
    latest = sorted(loads, key=lambda ld: ld.manifest["as_of"][0])[-1]
    # validates the selection against the latest cut (unknown names raise UnknownNode)
    rep = report(latest, loads, period, country, l3, l4, l5, l6, level, mgmt_level)
    lev = _lev(level, mgmt_level)
    by1, by2 = _below_levels(org)
    cuts, nodes = _node_rows(loads, period, country, org, lev, by1, by2)
    last = cuts[-1]
    ref_cat = rep["headline"][period].get("categories") or {}
    label = "Iberia" if rep["label"] == "Iberia" else rep["label"]

    recs: list[dict[str, Any]] = []
    for path, by_cut in nodes.items():
        cur = by_cut.get(last)
        if cur is None or (cur["fte"] or 0) < MIN_FTE:
            continue
        gaps = [_gap(by_cut.get(c)) for c in cuts]
        present = [g for g in gaps if g is not None]
        below = [g for g in present if g < BELOW_PP]
        chgs = [by_cut[c]["chg"] * 100 for c in cuts if c in by_cut and by_cut[c]["chg"] is not None]
        jumps = [b - a for a, b in zip(chgs, chgs[1:], strict=False)]  # the noise of a node: how its chargeability jumps from one cut to the next
        trend = None
        if len(present) >= 4:
            trend = sum(present[-2:]) / 2 - sum(present[:2]) / 2
        elif len(present) >= 2:
            trend = present[-1] - present[0]
        noise = _std(jumps)
        deficit = cur.get("deficit_h")  # lo trae ya la fila (``views._row``)
        # what its non-chargeable time is made of: the category it has most in excess against the selection as a whole
        cats = cur.get("categories") or {}
        excess = {k: (cats.get(k) or 0.0) - (ref_cat.get(k) or 0.0) for k in cats}
        top = max(excess, key=lambda k: excess[k]) if excess else None
        made_of = None
        if top is not None and excess[top] > 0:
            made_of = {"key": top, "excess_pp": excess[top] * 100, "unassigned_fte": (cats.get("S&U") or 0.0) * (cur["fte"] or 0.0)}
        recs.append({
            "path": list(path), "label": " > ".join(path), "depth": len(path),
            "cuts_present": len(present), "cuts_below": len(below), "gaps": gaps,
            "worst": min(present) if present else None, "trend_pp": trend,
            "trend": None if trend is None else ("improves" if trend >= TREND_PP else "worsens" if trend <= -TREND_PP else "stable"),
            "noise_pp": noise, "last_jump_unusual": bool(noise is not None and jumps and abs(jumps[-1]) > noise),
            "chronic": bool(present) and len(below) == len(present) and len(present) >= 2,
            "deficit_h": deficit, "sustained_h": None if deficit is None else (deficit * len(below) / len(present) if deficit < 0 and present else deficit),
            "fte": cur["fte"], "chg": cur["chg"], "goal": cur["goal"], "goal_source": cur["goal_source"], "var_pp": cur["var_pp"],
            "var_pp_exact": cur["var_pp_exact"], "made_of": made_of,
        })

    # 1. whom to review first
    negative = sorted((r for r in recs if (r["sustained_h"] or 0) < 0), key=lambda r: r["sustained_h"])
    review = {"rows": negative[:REVIEW_ROWS], "n_below": len(negative), "n_nodes": len(recs)}

    # 2. chronic or recent
    persistence = sorted(recs, key=lambda r: (-r["cuts_below"], r["worst"] if r["worst"] is not None else 0.0))
    counts = {"chronic": sum(1 for r in recs if r["chronic"]), "improves": sum(1 for r in recs if r["trend"] == "improves"),
              "worsens": sum(1 for r in recs if r["trend"] == "worsens"), "nodes": len(recs)}

    # 4. what a healthy aggregate hides: each first-level node and the units below it that are under target
    hidden = []
    for r in (x for x in recs if x["depth"] == 1):
        kids = [x for x in recs if x["depth"] == 2 and x["path"][0] == r["path"][0]]
        under = [k for k in kids if (k["deficit_h"] or 0.0) < 0]  # units short of hours: the gross deficit the aggregate hides
        worst = min(under, key=lambda k: k["deficit_h"] or 0.0, default=None)
        hidden.append({
            "label": r["label"], "fte": r["fte"], "aggregate_gap_pp": r["var_pp_exact"], "looks_healthy": r["var_pp_exact"] is not None and r["var_pp_exact"] >= BELOW_PP,
            "internal_deficit_h": sum(k["deficit_h"] or 0.0 for k in under), "units_below": len(under), "units": len(kids),
            "worst": None if worst is None else {"label": worst["label"].split(" > ")[-1], "gap_pp": worst["var_pp_exact"], "deficit_h": worst["deficit_h"], "fte": worst["fte"]},
        })
    hidden.sort(key=lambda h: h["internal_deficit_h"])

    out = {
        "period": period, "label": label, "filters": rep["filters"], "cuts": cuts, "kind": {"first": by1, "second": by2},
        "thresholds": {"min_fte": MIN_FTE, "below_pp": BELOW_PP, "trend_pp": TREND_PP},
        "review": review, "persistence": {"rows": persistence, "counts": counts}, "mix": _mix(loads, period, country, org, lev, by1, cuts),
        "hidden": {"rows": hidden}, "reference": "Iberia" if not (country or org or level) else label,
    }
    out = views.clean(out)
    if len(_ANALYSIS_CACHE) > 24:
        _ANALYSIS_CACHE.clear()
    _ANALYSIS_CACHE[key] = out
    return out


def _mix(loads: list[StoredLoad], period: str, country: str | None, org: dict[str, str], lev: dict[str, str], by1: str, cuts: list[str]) -> dict[str, Any] | None:
    """The move of the selection between the last two cuts split into what each unit did (rate, at today's weight) and how the weight
    moved between units (mix, at yesterday's chargeability). The two add up to the move of the REAL total; what does not
    add up (units that enter or leave, the ones the portal does not show) is declared apart, never spread."""
    if len(cuts) < 2:
        return None
    by_id = {ld.manifest["as_of"][0]: ld for ld in loads}
    scope = _scope(country, org, lev)
    seen: dict[str, dict[str, dict[str, Any]]] = {}
    totals: dict[str, dict[str, Any]] = {}
    for c in cuts[-2:]:
        ld = by_id[c]
        sub = _select(ld.fact, country, org, lev)
        d = sub[sub["period_type"] == period]
        if d.empty:
            return None
        totals[c] = _total(sub, ld.goals, period, scope, "total")
        seen[c] = {r["label"]: r for r in _table(sub, ld.goals, period, by1, 1.0, official=not country and not org and not lev) if r["label"] != views.DIRECT}
    c0, c1 = cuts[-2], cuts[-1]
    t0, t1 = totals[c0]["chg"], totals[c1]["chg"]
    if t0 is None or t1 is None:
        return None
    s0 = sum(r["std_hrs"] or 0.0 for r in seen[c0].values())
    s1 = sum(r["std_hrs"] or 0.0 for r in seen[c1].values())
    rows = []
    for name in sorted(set(seen[c0]) & set(seen[c1])):
        a, b = seen[c0][name], seen[c1][name]
        if a["chg"] is None or b["chg"] is None or s0 <= 0 or s1 <= 0:
            continue
        w0, w1 = (a["std_hrs"] or 0.0) / s0, (b["std_hrs"] or 0.0) / s1
        rate, mix = w1 * (b["chg"] - a["chg"]) * 100, (w1 - w0) * a["chg"] * 100
        rows.append({"label": name, "contribution_pp": rate + mix, "rate_pp": rate, "mix_pp": mix, "chg_from": a["chg"], "chg_to": b["chg"], "weight_from": w0, "weight_to": w1, "fte": b["fte"]})
    rate_t, mix_t = sum(r["rate_pp"] for r in rows), sum(r["mix_pp"] for r in rows)
    total = (t1 - t0) * 100
    rows.sort(key=lambda r: r["contribution_pp"])
    return {
        "from": c0, "to": c1, "chg_from": t0, "chg_to": t1, "total_pp": total, "rate_pp": rate_t, "mix_pp": mix_t,
        "unassigned_pp": total - rate_t - mix_t, "dominant": "rate" if abs(rate_t) >= abs(mix_t) else "mix", "rows": rows,
    }
