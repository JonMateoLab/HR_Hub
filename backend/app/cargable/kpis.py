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

from app.cargable.ingest import HOUR_CATEGORIES

SUM_COLS = ["fte", "std_hrs", "chg_hrs", "mon_var_kusd", "absence_hrs", *HOUR_CATEGORIES]
CATEGORY_LABELS = {"bd_hrs": "BD", "mdi_hrs": "MD&I", "mo_hrs": "M&O", "susp_hrs": "S&U", "pdr_hrs": "PD&R"}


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
        out = out.reset_index()
    else:
        out = f[SUM_COLS].sum(min_count=1).to_frame().T
        out["dynamic_goal"] = _weighted_dynamic_goal(f)
        out["prev_chg"] = _weighted_prev(f)
    out["chg"] = out["chg_hrs"] / out["std_hrs"].where(out["std_hrs"] > 0)
    for c, label in CATEGORY_LABELS.items():
        out[f"pct_{label}"] = out[c] / out["std_hrs"].where(out["std_hrs"] > 0)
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


def base_hours(fact: pd.DataFrame, period: str) -> float:
    """Available hours of the WHOLE cut for one period: the fixed denominator of every impact.

    It is read from the unfiltered fact on purpose. A filter must narrow the NUMERATOR of an impact and leave the
    yardstick where it is; that is what makes the impacts of the children add up to the impact of their parent and the
    services add up to Iberia, instead of each slice showing a bigger number than the whole (spec §2.3).
    """
    f = fact[fact["period_type"] == period]
    total = float(f["std_hrs"].fillna(0).sum())
    return total if total > 0 else float("nan")


def deficit_hours(chg_hrs: float | None, goal: float | None, std_hrs: float | None) -> float | None:
    """Hours short of the target: charged hours minus target x available hours. Negative = below target.

    It counts HOURS, not points, so it is additive over any set of leaves whatever goal each one carries. ``None`` when
    the row has no target or no hours to compare with ("Sin objetivo": nothing is invented).
    """
    if goal is None or std_hrs is None or chg_hrs is None:
        return None
    if any(isinstance(v, float) and np.isnan(v) for v in (chg_hrs, goal, std_hrs)):
        return None
    return float(chg_hrs) - float(goal) * float(std_hrs)


def impact_pp(deficit_h: float | None, base_hrs: float | None) -> float | None:
    """The shortfall of ``deficit_h`` hours expressed as points of the WHOLE cut's chargeability.

    ``base_hrs`` is ``base_hours`` for the period and never follows the filters, so this figure reads as «what this
    slice costs Iberia» and the slices add up. It is NOT the gap of the slice against its own target: that is
    ``var_goal_pp``, which divides by the slice's own hours and therefore cannot be added up.
    """
    if deficit_h is None or base_hrs is None:
        return None
    if not np.isfinite(base_hrs) or base_hrs <= 0:
        return None
    return float(deficit_h) / float(base_hrs) * 100.0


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
