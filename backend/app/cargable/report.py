"""El Resumen (la portada del área): un recorte de Iberia enseñado como lo enseña el resumen ejecutivo del correo.
Todo sale de ``views`` / ``kpis`` —la misma agregación, los mismos objetivos, las mismas filas—: aquí no se calcula
nada nuevo, solo se corta y se ordena.

**El recorte es el perímetro compartido** (``perimeter.py``, ADR-0050): un nodo del árbol de organización más los
cinco filtros de detalle que se le acumulan. Antes esta pantalla tenía el suyo propio —país y Org Unit L3, dos
columnas del extracto—, así que cambiar a Foco perdía lo elegido y «Digital Core» se escribía de dos maneras.

Reglas del recorte (las pone ``perimeter``, no este módulo)
* sin nada ........... Iberia entera; el objetivo OFICIAL aplica a la raíz y a cada servicio (nodo de profundidad 1)
* un nodo ............ ese subárbol; la tabla principal pasa a ser **sus hijos**, con «(directos)» para las personas
                       colgadas del propio nodo, que nunca heredan el objetivo oficial del padre
* cualquier detalle .. el objetivo oficial deja de existir para ese recorte: se usa el dinámico, marcado como «~»
Las unidades ocultas (``hidden_units.yaml``) ni se listan ni se ofrecen como filtro.

Cada tabla es donde se ELIGE su dimensión, así que **ignora su propio filtro**: la de países no aplica el filtro de
país y la de Management Level Group no aplica el de nivel. Si lo aplicaran, al elegir España la tabla de países se
quedaría con una sola fila y no habría forma de cambiar de país desde ella.

El resumen de texto es por reglas (sin LLM): solo repite cifras que ya están en la página.

TRACE: spec §2.3, §2.9, §5, ADR-0050
"""

from __future__ import annotations

from typing import Any

import pandas as pd

from app.cargable import perimeter, views
from app.cargable.fmt import kusd, num, pct, pp
from app.cargable.kpis import CATEGORY_LABELS, aggregate, display_var_pp, with_effective_goal
from app.cargable.repo import StoredLoad

MIN_FTE_HIGHLIGHT = 10  # rows with fewer people are tables' business, not headlines (2 FTE at +32 pp says nothing)
TOP_N = 3


def _total(sub: pd.DataFrame, goals: pd.DataFrame, period: str, scope: str, label: str) -> dict[str, Any]:
    r = views._scoped(sub, goals, period, scope)
    return views._row(label, r, float(r["fte"]) if pd.notna(r["fte"]) else None)


def _table(sub: pd.DataFrame, goals: pd.DataFrame, period: str, by: str, node_fte: float) -> list[dict[str, Any]]:
    """Filas de ``sub`` agrupadas por una dimensión de detalle (nivel, país...), la más grande primero.

    Ninguna de estas agrupaciones tiene objetivo oficial: un recorte por nivel o por país no es un servicio, así que
    `with_effective_goal` cae en el dinámico (spec §2.3). Lo vacío se nombra «(sin dato)» en vez de desaparecer.
    """
    d = sub.assign(**{by: sub[by].where(sub[by].notna(), views.NO_DATA)})
    agg = with_effective_goal(aggregate(d, period, [by]), goals, period, [by])
    rows = [views._row(str(r[by]), r, node_fte, **{by: str(r[by])}) for _, r in agg.iterrows()]
    return views.sort_rows(rows, by)


def _children_table(sub: pd.DataFrame, goals: pd.DataFrame, period: str, prefix: str, node_fte: float,
                    *, official: bool) -> list[dict[str, Any]]:
    """Las unidades que cuelgan del perímetro: sin perímetro, los servicios; dentro de uno, lo que tiene debajo.

    Sustituye al antiguo «por l3 o por l4»: el árbol del extracto baja más de dos niveles (hay L5), así que la tabla
    principal es SIEMPRE «los hijos de donde estoy» y vale a cualquier profundidad.

    Cada hijo se agrupa por su **ruta completa**, no por su nombre, porque es lo que permite a `with_effective_goal`
    dar el objetivo OFICIAL a un servicio —un nodo de profundidad 1— y el dinámico a todo lo demás. Los «(directos)»
    llevan una ruta que nunca es un servicio (``Digital Core > (directos)``), así que **no heredan** el objetivo
    oficial del padre: son un trozo del servicio, no el servicio. Con un filtro de detalle puesto, una clave constante
    apaga el objetivo oficial para todas las filas.
    """
    etiquetas = sub["node_path"].map(lambda p: views._child_label(p, prefix))
    d = sub.assign(node_path=etiquetas if not prefix else etiquetas.radd(prefix + views.SEP))
    keys = ["node_path"]
    if not official:
        d = d.assign(_g="x")
        keys = ["node_path", "_g"]
    agg = with_effective_goal(aggregate(d, period, keys), goals, period, keys)
    hidden = views.hidden_units()
    rows = []
    for _, r in agg.iterrows():
        ruta = str(r["node_path"])
        etiqueta = views._child_label(ruta, prefix)
        if not prefix and ruta in hidden:
            continue
        directo = etiqueta == views.DIRECT
        # Los «(directos)» no son un nodo al que se pueda entrar: no se les da ruta, para que la pantalla no ofrezca
        # un enlace a un sitio que no existe.
        rows.append(views._row(etiqueta, r, node_fte, path=None if directo else ruta, direct=directo))
    return views.sort_rows(rows)


def _trend(loads: list[StoredLoad], period: str, path: str | None, details: dict[str, str | None]) -> list[dict[str, Any]]:
    """Chargeability, objetivo e impacto del MISMO perímetro en cada corte (del más antiguo al último).

    Un corte donde el perímetro no tiene horas es un hueco, no un cero: la línea se salta ese punto en vez de dibujar
    una caída que no ocurrió.
    """
    points: list[dict[str, Any]] = []
    prev: float | None = None
    for ld in sorted(loads, key=lambda x: x.manifest["as_of"][0]):
        as_of = ld.manifest["as_of"][0]
        prefix, sub = perimeter.apply(ld.fact, path, details)
        scope = perimeter.scope_for(prefix, details)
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


def report(load: StoredLoad, loads: list[StoredLoad], period: str, path: str | None = None,
           details: dict[str, str | None] | None = None) -> dict[str, Any]:
    """La página entera para un corte (``load``), un periodo y un perímetro. ``loads`` son todos los cortes (la tendencia)."""
    views._check_period(period)
    details = perimeter.normalize(details)
    prefix, sub = perimeter.apply(load.fact, path, details)
    if sub[sub["period_type"] == period].empty:
        raise views.UnknownNode(f"Sin filas para el perímetro: path={path!r}, filtros={details!r}")
    scope = perimeter.scope_for(prefix, details)
    label = perimeter.label(prefix, details)
    chips = perimeter.chips(prefix, details)
    sin_detalles = not any(v is not None for v in details.values())
    goals = load.goals

    headline = {p: _total(sub, goals, p, scope, f"Total {label}") for p in views.PERIODS}  # «Total Iberia», como el total de cualquier tabla
    head = headline[period]
    node_fte = head["fte"] or 0.0
    main_rows = _children_table(sub, goals, period, prefix, node_fte, official=sin_detalles)

    # Cada tabla es donde se ELIGE su dimensión, así que ignora su propio filtro: con España puesto, la tabla de
    # países seguiría teniendo una sola fila y no habría desde dónde cambiar de país. Su total es el del perímetro
    # SIN ese filtro, que es con lo que hay que comparar sus porcentajes.
    def _dimension(key: str, titulo: str) -> dict[str, Any]:
        otros = {**details, key: None}
        _, osub = perimeter.apply(load.fact, path, otros)
        total = _total(osub, goals, period, perimeter.scope_for(prefix, otros), f"Total {perimeter.label(prefix, otros)}")
        return {"title": titulo, "rows": _table(osub, goals, period, key, total["fte"] or 0.0), "total": total,
                "ignores": key if details.get(key) else None}

    points = _trend(loads, period, path, details)  # recorre todos los cortes: una sola vez
    main_title = f"Dentro de {views._split(prefix)[-1]}" if prefix else "Org Unit L3 (servicios)"
    return views.clean({
        "load_id": load.load_id, "period": period, "as_of": load.manifest.get("as_of", [None])[0],
        "filters": {"path": prefix, "details": details, "chips": chips,
                    "options": perimeter.options(load, period, path, details)},
        "label": label,
        "headline": headline,
        "main": {"kind": "node", "title": main_title, "rows": main_rows, "total": head},
        "levels": _dimension("level", "Management Level Group"),
        "countries": _dimension("country", "País"),
        "trend": {"period": period, "points": points},
        "summary": _summary(label, period, head, main_rows, points, load.load_id),
        "category_labels": list(CATEGORY_LABELS.values()),
    })
