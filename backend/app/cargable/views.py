"""Views of the chargeability monitor as plain JSON-able dicts (spec §5). No numbers are computed here: every figure comes
from ``kpis`` (hours-based aggregation, effective goal) so the portal and the API can never disagree.

Variance convention (ADR A7): ``var_pp`` is the official report's (difference of percentages rounded to 1 decimal);
``var_pp_exact`` is the unrounded gap and is what alerts and thresholds use.
"""

from __future__ import annotations

import functools
import math
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import yaml

from app.cargable.ingest import ORDERED_DIMS, value_rank
from app.cargable.kpis import (
    CATEGORY_LABELS,
    aggregate,
    base_hours,
    deficit_hours,
    display_var_pp,
    impact_pp,
    with_effective_goal,
)
from app.cargable.paths import CONFIG_DIR
from app.cargable.repo import StoredLoad

HIDDEN_UNITS_PATH = CONFIG_DIR / "hidden_units.yaml"
PERIODS = ("PTD", "QTD")  # los DOS bloques que trae el extracto
# Lo que una pantalla puede pedir: los dos del extracto y el ejercicio, que no viene en el fichero y se encadena a
# partir de los cortes guardados (``ytd.chain``, ADR-0052). Las alertas y la calidad siguen leyendo solo PERIODS.
VIEW_PERIODS = (*PERIODS, "YTD")
DIRECT = "(direct)"  # people attached to the node itself, so a node always equals the sum of its children
NO_DATA = "(no data)"  # leaves where a fine field (country, job family...) is empty
DIMENSIONS = {"country": "Country", "mgmt_level": "Management Level", "job_family": "Job Family Group",
              "industry": "Industry"}
SEP = " > "


class UnknownNode(LookupError):
    pass


# Lo que hace que una fila tenga algo que leer: gente, horas disponibles o horas cargadas. En las tablas de horas la
# columna se llama distinta, asi que se miran todas y basta con que una traiga numero.
_NOT_EMPTY = ("fte", "std_hrs", "chg_hrs", "hours")


def drop_empty(rows: list[dict[str, Any]], keep: str | None = None) -> list[dict[str, Any]]:
    """Quita las filas que no tienen a NADIE ni nada que ensenar: 0 FTE, ninguna hora disponible y ninguna cargada (ADR-0053).

    Un corte arrastra unidades que existen en el arbol pero que ese mes no tienen gente -una L4 recien creada, un pais
    sin nadie de ese nivel-: salian con un guion en todas las columnas y sin objetivo con el que compararlas, ocupando
    sitio sin decir nada. No cambia ninguna cifra, porque lo que se quita suma cero y los totales siguen cuadrando.
    Una fila CON gente pero sin objetivo se queda: ahi si hay algo que mirar. Y ``keep`` nombra la fila que NUNCA se
    quita -la que esta seleccionada-: si eliges un nodo vacio, la pantalla tiene que ensenartelo vacio, no en blanco.
    """
    return [r for r in rows if r["label"] == keep or any(r.get(k) for k in _NOT_EMPTY)]


def sort_rows(rows: list[dict[str, Any]], dim: str | None = None, key: str = "fte") -> list[dict[str, Any]]:
    """Orden de presentacion de una lista de filas: por defecto la mas grande primero (``key``, normalmente el FTE).

    El Management Level Group y el Management Level son ESCALAFONES: se ordenan por senioridad
    (``ingest.LEVEL_ORDER`` y el CL que viene en el propio valor), de Accenture Leadership arriba a Associate abajo,
    porque la lista se lee como un escalafon y un orden por tamano la vuelve ilegible -«11-Analyst» antes que
    «5-Associate Director»-. El tamano sigue desempatando lo que no esta en el escalafon.

    Es el UNICO sitio donde se ordena una lista de filas de las vistas, para que las pantallas que ensenan niveles no
    puedan discrepar entre si (ADR-0045). No cambia ninguna cifra: solo el orden en que se leen.
    """
    size = lambda x: -(x.get(key) or 0)  # noqa: E731
    if dim in ORDERED_DIMS:
        return sorted(rows, key=lambda x: (value_rank(dim, str(x["label"])), size(x)))
    return sorted(rows, key=size)


@functools.lru_cache(maxsize=8)
def _read_hidden(path: str, mtime_ns: int) -> tuple[frozenset[str], frozenset[str]]:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    as_set = lambda key: frozenset(str(u) for u in (raw.get(key) or []))  # noqa: E731
    return as_set("hidden_units"), as_set("no_people_units")


def _hidden_config(path: Path | None) -> tuple[frozenset[str], frozenset[str]]:
    p = path or HIDDEN_UNITS_PATH
    return _read_hidden(str(p), p.stat().st_mtime_ns) if p.exists() else (frozenset(), frozenset())


def hidden_units(path: Path | None = None) -> frozenset[str]:
    """Org Unit L3 names the portal does not show (``config/cargable/hidden_units.yaml``): left out of every list, tree,
    ranking, evolution, quality evidence and Consulta. The totals of Iberia keep them (so they still reconcile with the
    official report). Re-read when the file changes."""
    return _hidden_config(path)[0]


def no_people_units(path: Path | None = None) -> frozenset[str]:
    """Units that must have no people: the quality alert ``unit-with-people`` fires if one of them has FTE."""
    return _hidden_config(path)[1]


def is_hidden_path(path: str) -> bool:
    """True for a node path (``Unit > Sub-unit``) that belongs to a hidden unit."""
    head = path.split(SEP, 1)[0]
    return head in hidden_units()


def clean(obj: Any) -> Any:
    """numpy -> python, NaN/inf -> None (strict JSON)."""
    if isinstance(obj, dict):
        return {k: clean(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [clean(v) for v in obj]
    if isinstance(obj, (np.floating, float)):
        v = float(obj)
        return None if (math.isnan(v) or math.isinf(v)) else v
    if isinstance(obj, np.integer):
        return int(obj)
    if isinstance(obj, np.bool_):
        return bool(obj)
    return obj


def _check_period(period: str) -> str:
    if period not in VIEW_PERIODS:
        raise ValueError(f"period must be one of {VIEW_PERIODS}")
    return period


def _row(label: str, r: pd.Series, total_fte: float | None = None, base_hrs: float | None = None,
         **extra: Any) -> dict[str, Any]:
    """One table row. ``base_hrs`` is the whole cut's available hours (``kpis.base_hours``): give it and the row also
    carries ``deficit_h`` and ``impact_pp``, the additive pair. Leave it out and both are ``None``: an impact without its
    fixed yardstick would be a different number on every screen."""
    fte = float(r["fte"]) if pd.notna(r["fte"]) else 0.0
    deficit = deficit_hours(r["chg_hrs"], r["goal"], r["std_hrs"])
    return clean(
        {
            "label": label,
            "fte": fte,
            "fte_share": (fte / total_fte) if total_fte else None,
            "std_hrs": r["std_hrs"],
            "chg_hrs": r["chg_hrs"],
            "chg": r["chg"],
            "goal": r["goal"],
            "goal_source": str(r["goal_source"]),
            "var_pp": r["var_goal_pp_display"],
            "var_pp_exact": r["var_goal_pp"],
            # hours short of target, and what they cost the WHOLE cut: both add up, unlike var_pp (ADR-0057)
            "deficit_h": deficit,
            "impact_pp": impact_pp(deficit, base_hrs),
            "mon_var_kusd": r["mon_var_kusd"],
            # previous period: the source's exact value on service totals and the root, an ESTIMATE elsewhere
            "prev_chg": r["prev_chg"],
            "prev_is_estimate": bool(r["prev_is_estimate"]),
            "var_prev_pp": r["var_prev_pp_display"],
            "var_prev_pp_exact": r["var_prev_pp"],
            "categories": {lab: r[f"pct_{lab}"] for lab in CATEGORY_LABELS.values()},
            **extra,
        }
    )


def _scoped(sub: pd.DataFrame, goals: pd.DataFrame, period: str, scope: str) -> pd.Series:
    """Aggregate one set of leaves as a single row. ``scope`` decides where an OFFICIAL target may apply:
    'total' (the root), 'l3' (one service) or 'none' (anything else: dynamic goal only, spec §2.3)."""
    if scope == "total":
        agg = aggregate(sub, period)
        return with_effective_goal(agg, goals, period).iloc[0]
    if scope == "l3":
        agg = aggregate(sub, period, ["l3"])
        return with_effective_goal(agg, goals, period, ["l3"]).iloc[0]
    sub = sub.assign(_g="x")
    agg = aggregate(sub, period, ["_g"])
    return with_effective_goal(agg, goals, period, ["_g"]).iloc[0]


def _meta(load: StoredLoad, period: str) -> dict[str, Any]:
    return {"load_id": load.load_id, "period": period, "as_of": load.manifest.get("as_of", [None])[0]}


def summary(load: StoredLoad, period: str) -> dict[str, Any]:
    _check_period(period)
    f = load.fact
    total = _scoped(f, load.goals, period, "total")
    d = f[f["period_type"] == period]
    cats = {lab: {"hours": float(d[c].sum()), "pct": float(d[c].sum() / d["std_hrs"].sum())}
            for c, lab in CATEGORY_LABELS.items()}
    return clean({**_meta(load, period), "total": _row("Total Iberia", total, float(total["fte"]), base_hours(f, period)),
                  "categories": cats, "dq": _dq_without_hidden_units(load.dq)["summary"]})


def _grouped(load: StoredLoad, period: str, by: list[str]) -> list[dict[str, Any]]:
    agg = aggregate(load.fact, period, by)
    agg = with_effective_goal(agg, load.goals, period, by)
    total_fte = float(agg["fte"].sum())
    base = base_hours(load.fact, period)
    hidden = hidden_units()
    rows = []
    for _, r in agg.iterrows():
        if "l3" in by and r["l3"] in hidden:
            continue
        label = SEP.join(str(r[k]) for k in by)
        rows.append(_row(label, r, total_fte, base, **{k: r[k] for k in by}))
    return sort_rows(drop_empty(rows), by[0] if len(by) == 1 else None)


def by_service(load: StoredLoad, period: str) -> dict[str, Any]:
    _check_period(period)
    total = _scoped(load.fact, load.goals, period, "total")
    return clean({**_meta(load, period), "rows": _grouped(load, period, ["l3"]),
                  "total": _row("Total Iberia", total, float(total["fte"]), base_hours(load.fact, period))})


def by_level(load: StoredLoad, period: str) -> dict[str, Any]:
    _check_period(period)
    total = _scoped(load.fact, load.goals, period, "total")
    return clean({**_meta(load, period), "rows": _grouped(load, period, ["level"]),
                  "total": _row("Total Iberia", total, float(total["fte"]), base_hours(load.fact, period))})


def service_by_level(load: StoredLoad, period: str) -> dict[str, Any]:
    _check_period(period)
    return clean({**_meta(load, period), "rows": _grouped(load, period, ["l3", "level"])})


def _split(path: str | None) -> list[str]:
    return [p for p in (path or "").split(SEP) if p]


def _child_label(node_path: str, prefix: str) -> str:
    if not prefix:
        return node_path.split(SEP)[0]
    if node_path == prefix:
        return DIRECT
    return node_path[len(prefix) + len(SEP):].split(SEP)[0]


def _subtree(load: StoredLoad, path: str | None) -> tuple[str, pd.DataFrame, str]:
    """Leaves under an organisation node, its normalised path and the goal scope that applies to it: the official target
    exists only on the root ('total') and on a service ('l3'); any deeper node gets the dynamic goal only ('none')."""
    prefix = SEP.join(_split(path))
    f = load.fact
    sub = f[(f["node_path"] == prefix) | f["node_path"].str.startswith(prefix + SEP)] if prefix else f
    if sub.empty:
        raise UnknownNode(f"Unknown node: {path!r}")
    depth = len(_split(prefix))
    return prefix, sub, "total" if depth == 0 else ("l3" if depth == 1 else "none")


def tree(load: StoredLoad, period: str, path: str | None = None) -> dict[str, Any]:
    """One node of the organisation tree and its children (own people appear as ``(direct)``): children add up to the node."""
    _check_period(period)
    prefix, sub, node_scope = _subtree(load, path)
    depth = len(_split(prefix))
    node = _scoped(sub, load.goals, period, node_scope)

    labels = sub["node_path"].map(lambda p: _child_label(p, prefix))
    sub = sub.assign(_child=labels)
    rows = []
    node_fte = float(node["fte"])
    base = base_hours(load.fact, period)  # el patron de medida es el corte entero, no el subarbol que se mira
    hidden = hidden_units() if depth == 0 else frozenset()  # units that must have no people are not listed under Iberia
    for label, g in sub.groupby("_child", sort=False):
        if label in hidden:
            continue
        child_path = label if not prefix else (prefix if label == DIRECT else prefix + SEP + label)
        scope = "l3" if depth == 0 else "none"
        r = _scoped(g, load.goals, period, scope)
        has_children = bool((g["node_path"].str.startswith(child_path + SEP)).any()) if label != DIRECT else False
        rows.append(_row(label, r, node_fte, base, path=child_path, has_children=has_children, direct=label == DIRECT))
    # el arbol ensena las mismas filas que las tablas: una subunidad sin nadie y sin horas no es un hijo que mirar (ADR-0053)
    return clean({**_meta(load, period), "path": prefix, "node": _row(prefix or "Total Iberia", node, node_fte, base),
                  "children": sort_rows(drop_empty(rows))})


def by_dimension(load: StoredLoad, period: str, dim: str, path: str | None = None) -> dict[str, Any]:
    """One node (default: all Iberia) cut by country, management level, job family or industry.

    Official targets do not exist for these cuts (spec §2.9): every row uses the dynamic goal, or "No target".
    Leaves where the field is empty form ``(no data)`` so the rows always add up to the node.
    """
    _check_period(period)
    if dim not in DIMENSIONS:
        raise ValueError(f"dim must be one of {sorted(DIMENSIONS)}")
    prefix, sub, node_scope = _subtree(load, path)
    node = _scoped(sub, load.goals, period, node_scope)
    sub = sub.assign(**{dim: pd.Series(sub[dim], dtype=object).where(sub[dim].notna(), NO_DATA)})
    agg = with_effective_goal(aggregate(sub, period, [dim]), load.goals, period, [dim])
    node_fte = float(node["fte"])
    base = base_hours(load.fact, period)
    rows = [_row(str(r[dim]), r, node_fte, base, **{dim: r[dim]}) for _, r in agg.iterrows()]
    rows = sort_rows(drop_empty(rows), dim)
    return clean({**_meta(load, period), "dimension": dim, "dimension_label": DIMENSIONS[dim], "path": prefix,
                  "node": _row(prefix or "Total Iberia", node, node_fte, base), "rows": rows})


def bridge(load: StoredLoad, period: str) -> dict[str, Any]:
    """Contribution of each service to the monetized variance (additive, spec §2.4)."""
    _check_period(period)
    agg = aggregate(load.fact, period, ["l3"])
    total = float(agg["mon_var_kusd"].sum())
    rows = [{"label": r["l3"], "mon_var_kusd": r["mon_var_kusd"], "fte": r["fte"],
             "share_of_total": (r["mon_var_kusd"] / total) if total else None}
            for _, r in agg.sort_values("mon_var_kusd").iterrows() if r["l3"] not in hidden_units()]
    return clean({**_meta(load, period), "total_kusd": total, "rows": rows})


def evolution(loads: list[StoredLoad], period: str) -> dict[str, Any]:
    """Chargeability, goal, FTE, monetized and non-chargeable mix of every cut, for Iberia and for each service.

    ``prev_cut_chg`` / ``var_vs_prev_cut_pp`` compare each cut with the previous CUT (exact, from hours): for PTD this is
    the source's own 'previous period' (verified: Prev Chg % of a cut equals the PTD of the cut before).
    """
    _check_period(period)
    if not loads:
        raise UnknownNode("no cuts available")
    loads = sorted(loads, key=lambda ld: ld.manifest["as_of"][0])
    points: list[dict[str, Any]] = []
    services: dict[str, list[dict[str, Any]]] = {}
    prev_total: float | None = None
    prev_svc: dict[str, float | None] = {}
    for ld in loads:
        as_of = ld.manifest["as_of"][0]
        t = _scoped(ld.fact, ld.goals, period, "total")
        chg = float(t["chg"]) if pd.notna(t["chg"]) else None
        points.append(clean({
            "as_of": as_of, "load_id": ld.load_id, "fte": t["fte"], "chg": chg, "goal": t["goal"],
            "goal_source": str(t["goal_source"]), "var_pp": t["var_goal_pp_display"], "var_pp_exact": t["var_goal_pp"],
            "mon_var_kusd": t["mon_var_kusd"], "prev_cut_chg": prev_total,
            "var_vs_prev_cut_pp": (None if prev_total is None or chg is None
                                   else float(display_var_pp(chg, prev_total))),
            "categories": {lab: t[f"pct_{lab}"] for lab in CATEGORY_LABELS.values()},
        }))
        prev_total = chg
        agg = with_effective_goal(aggregate(ld.fact, period, ["l3"]), ld.goals, period, ["l3"])
        for _, r in agg.iterrows():
            if r["l3"] in hidden_units():
                continue
            c = float(r["chg"]) if pd.notna(r["chg"]) else None
            p = prev_svc.get(r["l3"])
            services.setdefault(r["l3"], []).append(clean({
                "as_of": as_of, "fte": r["fte"], "chg": c, "goal": r["goal"], "goal_source": str(r["goal_source"]),
                "var_pp": r["var_goal_pp_display"], "mon_var_kusd": r["mon_var_kusd"], "prev_cut_chg": p,
                "var_vs_prev_cut_pp": None if p is None or c is None else float(display_var_pp(c, p)),
            }))
            prev_svc[r["l3"]] = c
    return clean({"period": period, "cuts": [p["as_of"] for p in points], "points": points, "services": services})


def _dq_without_hidden_units(dq: dict[str, Any]) -> dict[str, Any]:
    """The ingest report with hidden units taken out of the checks that NAME units. A check that only flagged hidden units
    disappears; one that flagged others keeps them, with its text rewritten. The summary is recounted from what is left."""
    hidden = hidden_units()
    if not hidden:
        return dq
    checks = []
    for c in dq["checks"]:
        units = c.get("units")
        if units is None or not hidden.intersection(units):
            checks.append(c)
            continue
        kept = [u for u in units if u not in hidden]
        if kept:  # the source text embeds the list (``{units}``): rewrite that part
            checks.append({**c, "units": kept, "detail": c["detail"].replace(str(units), str(kept))})
    order = {"fail": 0, "warn": 1, "ok": 2}
    return {**dq, "checks": checks, "summary": {s: sum(1 for c in checks if c["status"] == s) for s in order}}


def quality(load: StoredLoad) -> dict[str, Any]:
    return clean({"load_id": load.load_id, "manifest": load.manifest, "dq": _dq_without_hidden_units(load.dq)})
