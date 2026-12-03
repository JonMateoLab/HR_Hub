"""KPI engine: one calculation point per displayed quantity (spec §4).

Rules that must never be bypassed:
* chargeability is ``sum(chg_hrs) / sum(std_hrs)``: percentages are never averaged;
* effective goal = official target if reported for the scope, else the dynamic goal, else "Sin objetivo" (``none``);
  ``goal_source`` always travels with the number;
* the monetized variance is a source value (against the DYNAMIC goal) and is only summed, never recomputed.

TRACE: spec §2.3, §2.4, §4
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from app.cargable.ingest import HOUR_CATEGORIES, NODE_SEP

SUM_COLS = ["fte", "std_hrs", "chg_hrs", "mon_var_kusd", "absence_hrs", *HOUR_CATEGORIES]
CATEGORY_LABELS = {"bd_hrs": "BD", "mdi_hrs": "MD&I", "mo_hrs": "M&O", "susp_hrs": "S&U", "pdr_hrs": "PD&R"}
# El mismo reparto en el periodo ANTERIOR, tal y como lo trae la fuente por hoja (porcentajes sin horas detras: la
# agregacion es una media ponderada por las horas de AHORA, igual que ``prev_chg``, y por tanto una ESTIMACION).
PREV_CATEGORY_COLS = {"bd_prev": "BD", "mdi_prev": "MD&I", "mo_prev": "M&O", "susp_prev": "S&U", "pdr_prev": "PD&R"}


def _round1(pct: pd.Series | float) -> pd.Series | float:
    """Round a percentage (0-100) to 1 decimal, half away from zero like Excel and the official report."""
    return np.floor(np.asarray(pct) * 10.0 + 0.5) / 10.0


def display_var_pp(chg: pd.Series | float, goal: pd.Series | float) -> pd.Series | float:
    """Variance in pp the way the official report prints it: difference of the two percentages ALREADY rounded to 1 decimal
    (Song: 82.4 - 83.4 = -1.0 although the exact gap is -1.08). Use it to match the report; ``var_goal_pp`` is the exact one."""
    return np.round(_round1(np.asarray(chg) * 100.0) - _round1(np.asarray(goal) * 100.0), 1)


def _weighted_dynamic_goal(g: pd.DataFrame) -> float:
    """Hours-weighted dynamic goal over the leaves that report one (leaves without goal are left out of both sides).

    An ESTIMATE: against the goals the source reports on service totals and the root it is off by 0.07 pp on average and
    0.19 pp at most (spec §2.3); the source's own weighting is unknown.
    """
    m = g["dynamic_goal"].notna() & (g["std_hrs"] > 0)
    w = g.loc[m, "std_hrs"].sum()
    return float((g.loc[m, "dynamic_goal"] * g.loc[m, "std_hrs"]).sum() / w) if w > 0 else np.nan


def _weighted_prev_categories(g: pd.DataFrame) -> pd.Series:
    """Reparto del tiempo no cargable en el periodo ANTERIOR, ponderado por las horas disponibles de AHORA.

    Misma naturaleza (y mismo aviso) que ``_weighted_prev``: la fuente da estos porcentajes por hoja sin horas detras,
    asi que el valor agregado es una ESTIMACION. Sirve para decir de que se mueve el cargable DENTRO del propio corte
    («el banquillo sube 2 pp»), sin necesitar el corte anterior; para el movimiento exacto entre cortes esta
    ``views.evolution``. Nunca se presenta como cifra exacta.
    """
    w = g["std_hrs"]
    out: dict[str, float] = {}
    for col in PREV_CATEGORY_COLS:
        m = g[col].notna() & (w > 0)
        total = w[m].sum()
        out[col] = float((g.loc[m, col] * w[m]).sum() / total) if total > 0 else np.nan
    return pd.Series(out)


def _weighted_prev(g: pd.DataFrame) -> float:
    """Hours-weighted previous-period chargeability of the leaves that report one (weights = CURRENT available hours).

    An ESTIMATE of the aggregate's previous value (off by 0.43 pp on the real root): the leaf-level 'Prev Chg %' has no
    hours behind it. ``with_effective_goal`` replaces it with the source's exact value on service totals and the root. For
    PTD the exact previous value of any node is the previous cut's PTD (``views.evolution``); for QTD it is the prior
    quarter's close.
    """
    m = g["prev_chg"].notna() & (g["std_hrs"] > 0)
    w = g.loc[m, "std_hrs"].sum()
    return float((g.loc[m, "prev_chg"] * g.loc[m, "std_hrs"]).sum() / w) if w > 0 else np.nan


def aggregate(fact: pd.DataFrame, period: str, by: list[str] | None = None) -> pd.DataFrame:
    """Aggregate leaves of one period. ``by=None`` gives a single total row."""
    f = fact[fact["period_type"] == period]
    keys = by or []
    if keys:
        grouped = f.groupby(keys, dropna=False)
        out = grouped[SUM_COLS].sum(min_count=1)
        out["dynamic_goal"] = grouped.apply(_weighted_dynamic_goal, include_groups=False)
        out["prev_chg"] = grouped.apply(_weighted_prev, include_groups=False)
        prev_cats = grouped.apply(_weighted_prev_categories, include_groups=False)
        for col in PREV_CATEGORY_COLS:
            out[col] = prev_cats[col]
        out = out.reset_index()
    else:
        out = f[SUM_COLS].sum(min_count=1).to_frame().T
        out["dynamic_goal"] = _weighted_dynamic_goal(f)
        out["prev_chg"] = _weighted_prev(f)
        prev_cats = _weighted_prev_categories(f)
        for col in PREV_CATEGORY_COLS:
            out[col] = prev_cats[col]
    std = out["std_hrs"].where(out["std_hrs"] > 0)
    out["chg"] = out["chg_hrs"] / std
    for c, label in CATEGORY_LABELS.items():
        out[f"pct_{label}"] = out[c] / std
    for c, label in PREV_CATEGORY_COLS.items():
        out[f"prev_pct_{label}"] = out[c]
    # La ausencia esta FUERA de la base de horas disponibles (spec §2.2): no es un trozo del 100 % como las demas
    # categorias, es capacidad que ese periodo no existio. Se expresa sobre las horas disponibles y puede pasar del 100 %.
    out["pct_absence"] = out["absence_hrs"] / std
    # Horas de Susp & Unassign traducidas a personas a tiempo completo del periodo: ``susp_hrs / (std_hrs / fte)``.
    # Es la capacidad disponible que no se ha asignado, en la unidad en la que se habla de plantilla.
    out["bench_fte"] = out["susp_hrs"] * out["fte"].where(out["fte"] > 0) / std
    out["fte_share"] = out["fte"] / out["fte"].sum() if keys else 1.0
    return out


def with_effective_goal(agg: pd.DataFrame, goals: pd.DataFrame, period: str, by: list[str] | None = None) -> pd.DataFrame:
    """Add ``official_target``, ``goal``, ``goal_source`` and ``var_goal_pp`` (percentage points, unrounded).

    Official targets only exist on service totals (L3) and on the root, so for any other grouping the dynamic goal applies.

    ADR A7: the UI shows ``var_goal_pp_display`` (the official report's convention) by default; alerts, thresholds and any
    further calculation use the exact ``var_goal_pp``. The same goes for ``var_prev_pp`` (vs the previous period). The
    previous value is the source's own on service totals and the root; elsewhere it is an hours-weighted ESTIMATE
    (``prev_is_estimate``; off by 0.43 pp on the root, so it is never shown as if it were exact).
    """
    out = agg.copy()
    g = goals[goals["period_type"] == period]
    has_prev_src = "prev_chg" in g.columns
    if not by:
        official = g[g["scope"] == "total"]["official_target"]
        out["official_target"] = official.iloc[0] if len(official) else np.nan
        prev_src = g[g["scope"] == "total"]["prev_chg"].iloc[0] if has_prev_src and (g["scope"] == "total").any() else np.nan
        out["prev_source"] = prev_src
    elif by == ["l3"]:
        m = g[g["scope"] == "l3"].set_index("l3")["official_target"]
        out["official_target"] = out["l3"].map(m)
        out["prev_source"] = out["l3"].map(g[g["scope"] == "l3"].set_index("l3")["prev_chg"]) if has_prev_src else np.nan
    elif by == ["node_path"]:
        # Un nodo de profundidad 1 ES un servicio L3 sin filtrar, asi que le aplica el objetivo OFICIAL (spec §2.3);
        # por debajo no existe y se usa el dinamico. Sin esta rama, agrupar por ``node_path`` le daria a los servicios
        # un objetivo distinto del que ensena el resto del portal, y las dos pantallas discreparian.
        svc = g[g["scope"] == "l3"].set_index("l3")
        top = out["node_path"].where(~out["node_path"].astype(str).str.contains(NODE_SEP, regex=False))
        out["official_target"] = top.map(svc["official_target"])
        out["prev_source"] = top.map(svc["prev_chg"]) if has_prev_src else np.nan
    else:
        out["official_target"] = np.nan
        out["prev_source"] = np.nan
    # the source reports the EXACT previous value on service totals and the root: use it; elsewhere keep the estimate
    out["prev_is_estimate"] = out["prev_source"].isna()
    out["prev_chg"] = out["prev_source"].where(out["prev_source"].notna(), out["prev_chg"])
    has_off = out["official_target"].notna()
    has_dyn = out["dynamic_goal"].notna()
    out["goal"] = np.where(has_off, out["official_target"], out["dynamic_goal"])
    out["goal_source"] = np.where(has_off, "official", np.where(has_dyn, "dynamic", "none"))
    out["var_goal_pp"] = (out["chg"] - out["goal"]) * 100.0
    out["var_goal_pp_display"] = display_var_pp(out["chg"], out["goal"])
    out["var_prev_pp"] = (out["chg"] - out["prev_chg"]) * 100.0
    out["var_prev_pp_display"] = display_var_pp(out["chg"], out["prev_chg"])
    return out


def node_effect(fact: pd.DataFrame, period: str, node_prefix: str, scope_prefix: str = "") -> dict[str, float]:
    """Change in chargeability (pp) of ``scope_prefix`` (all if empty) caused by the node ``node_prefix``.

    Computed by removing the node from both numerator and denominator. Hours-based, deterministic.
    """
    f = fact[fact["period_type"] == period]
    if scope_prefix:
        f = f[f["node_path"].str.startswith(scope_prefix)]
    inside = f["node_path"].str.startswith(node_prefix)
    tot_std, tot_chg = f["std_hrs"].sum(), f["chg_hrs"].sum()
    rest_std, rest_chg = f.loc[~inside, "std_hrs"].sum(), f.loc[~inside, "chg_hrs"].sum()
    with_node = tot_chg / tot_std
    without = rest_chg / rest_std
    return {
        "chg_with": float(with_node),
        "chg_without": float(without),
        "effect_pp": float((with_node - without) * 100.0),
        "mon_var_kusd": float(f.loc[inside, "mon_var_kusd"].sum()),
        "fte": float(f.loc[inside, "fte"].sum()),
    }
