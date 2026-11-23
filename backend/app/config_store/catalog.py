"""Static catalogue of what is editable (business parameters only; never formulas, units, mappings or data).

TRACE: REQ FR-09; ADR-0027 (panel de configuración)
"""

from __future__ import annotations

from functools import lru_cache
from typing import Any

import yaml

from app.paths import CONFIG_DIR

ALERTS_YAML = CONFIG_DIR / "alerts.yaml"
SIGNALS_YAML = CONFIG_DIR / "signals.yaml"
PARAMS_YAML = CONFIG_DIR / "params.yaml"
LENSES_YAML = CONFIG_DIR / "lenses.yaml"

# Direction of each alert metric: a rule fires when the measure goes below (lt) or above (gt) the bound.
# The YAML of a disabled rule may carry `{lt: null}`, so the direction cannot be read from it alone.
METRIC_DIRECTION: dict[str, str] = {
    "rev_bw_plan_pct": "lt",
    "sales_bw_plan_pct": "lt",
    "cci_bw_plan_pp": "lt",
    "cci_bw_lfy_pp": "lt",
    "missing_rev_abs": "gt",
    "unmapped_plan": "gt",
}
# Unit of each alert metric's threshold (mirror of app/agents/diagnostico/metrics.py cmp_unit; k$ | ratio | pp).
METRIC_UNIT: dict[str, str] = {
    "rev_bw_plan_pct": "ratio",
    "sales_bw_plan_pct": "ratio",
    "cci_bw_plan_pp": "pp",
    "cci_bw_lfy_pp": "pp",
    "missing_rev_abs": "k$",
    "unmapped_plan": "k$",
}
METRIC_LABEL: dict[str, str] = {
    "rev_bw_plan_pct": "Revenue B/(W) Plan, en % del plan",
    "sales_bw_plan_pct": "Sales B/(W) Plan, en % del plan",
    "cci_bw_plan_pp": "CCI% B/(W) Plan, en puntos porcentuales (pp)",
    "cci_bw_lfy_pp": "CCI% B/(W) LFY, en pp",
    "missing_rev_abs": "Missing Rev pendiente de facturar, en k$",
    "unmapped_plan": "Plan de pequeñas cuentas sin realizar, en k$",
}
# Sane range of a signal condition value, per metric (min, max); None = unbounded.
SIGNAL_RANGE: dict[str, tuple[float | None, float | None]] = {
    "cci_pct": (-1.0, 1.0),
    "cci_bw_plan_pp": (-1.0, 1.0),
    "b2b": (0.0, 10.0),
    "backlog_months": (0.0, 120.0),
    "missing_rev": (0.0, None),
    "rev_gilc": (-10.0, 10.0),
    "top3_share": (0.0, 1.0),
    "top5_share": (0.0, 1.0),
    "revenue": (0.0, None),
    "rev_bw_plan_pct": (-1.0, 1.0),
}
SIGNAL_UNIT: dict[str, str] = {
    "cci_pct": "ratio",
    "cci_bw_plan_pp": "pp",
    "b2b": "x",
    "backlog_months": "meses",
    "missing_rev": "k$",
    "rev_gilc": "ratio",
    "top3_share": "ratio",
    "top5_share": "ratio",
    "revenue": "k$",
    "rev_bw_plan_pct": "ratio",
}
SIGNAL_METRIC_LABEL: dict[str, str] = {
    "cci_pct": "CCI%",
    "cci_bw_plan_pp": "CCI% B/(W) Plan",
    "b2b": "B2B",
    "backlog_months": "Backlog (meses de Revenue)",
    "missing_rev": "Missing Rev",
    "rev_gilc": "Rev GILC%",
    "top3_share": "Peso de las 3 primeras cuentas",
    "top5_share": "Peso de las 5 primeras cuentas",
    "revenue": "Revenue",
    "rev_bw_plan_pct": "Revenue B/(W) Plan, en % del plan",
}
LEVEL_LABEL: dict[str, str] = {
    "summary": "Total SPP PRD",
    "sub_cg": "Sub CG",
    "sub_ind": "Sub-Industria",
    "cluster": "Cluster",
    "mm_cluster": "Mid Market",
    "segment": "Segmento",
    "responsable_block": "Responsable",
    "top_clients": "Top Clients",
    "client": "Cliente",
}
# Levels that duplicate their parent level: allowed, but flagged (S5 noise, alerts.yaml header).
DUPLICATING_LEVELS = {"sub_ind", "client"}

ALERT_FIELDS = ("enabled", "revisar", "alerta", "min_abs", "min_abs_note", "levels")
SCOPES = ("alert", "signal", "param")


def _read(path) -> dict[str, Any]:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def default_alerts() -> dict[str, Any]:
    return _read(ALERTS_YAML)


@lru_cache(maxsize=1)
def default_signals() -> dict[str, Any]:
    return _read(SIGNALS_YAML)


@lru_cache(maxsize=1)
def default_params() -> dict[str, Any]:
    return _read(PARAMS_YAML)


@lru_cache(maxsize=1)
def allowed_levels() -> list[str]:
    """Levels that a rule may be evaluated at: those of the lens parts Diagnóstico evaluates (lenses.yaml)."""
    out: list[str] = []
    for lens in _read(LENSES_YAML)["lenses"].values():
        for part in lens["parts"]:
            if part.get("evaluate"):
                out += [lv for lv in part["levels"] if lv not in out]
    order = list(LEVEL_LABEL)
    return sorted(out, key=lambda lv: order.index(lv) if lv in order else len(order))


def signal_conditions(sig: dict[str, Any]) -> list[dict[str, Any]]:
    """Conditions of a signal in the order used by the `{t<i>}` placeholders: `all` then `any`."""
    return [*sig.get("all", []), *sig.get("any", [])]


def signal_field(i: int) -> str:
    return f"c{i}"
