"""Validation + display helpers for the Consulta tools, driven by the semantic layer (semantic.py).

Metrics = engine KPIs (engine/kpis.py: one call site per quantity) + additive columns the layer marks queryable.
Unknown dimension/measure -> ToolError; non-additive / undocumented columns -> refused with the reason (K-056).
Ratios/pp are shown as % / pp (fractions x100) so the LLM never scales anything.

TRACE: REQ FR-11 (TDS §7); K-012, K-013, K-030, K-054, K-055, K-056; semantic_layer.yaml
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from app.agents.consulta.semantic import fold, load_semantic_layer
from app.agents.diagnostico.engine import SMALL_ACCOUNTS, fmt_num
from app.engine.kpis import KPI_SPECS, UNITS
from app.semantic.catalog_v3 import multiple_ratio_keys

MAX_ROWS = 200

# Default KPI set for grouped answers (keeps the 200-row / token budget).
CORE_KPIS: tuple[str, ...] = (
    "Sales",
    "Revenue",
    "Contract CI",
    "CCI%",
    "Sales B/(W) Plan",
    "Revenue B/(W) Plan",
    "Missing Revenues",
)


@dataclass(frozen=True)
class Metric:
    key: str
    unit: str  # engine unit: k$ | k€ | ratio | pp | count
    kind: str  # "kpi" | "additive"


class ToolError(ValueError):
    """Reported to the LLM as {'error': ...}; never raised past the tool boundary."""


def extra_additive() -> dict[str, str]:
    return load_semantic_layer().extra_additive()


@lru_cache(maxsize=1)
def metric_catalog() -> dict[str, Metric]:
    cat = {s.key: Metric(s.key, s.unit, "kpi") for s in KPI_SPECS}
    cat.update({k: Metric(k, u, "additive") for k, u in extra_additive().items()})
    return cat


def kpi_formula(key: str) -> str | None:
    return next((k.formula for k in load_semantic_layer().kpis if k.key == key), None)


def refusal_reason(name: str) -> str | None:
    key = fold(name)
    for col, why in load_semantic_layer().refused().items():
        if fold(col) == key:
            return why
    if re.search(r"cci\s*%\s*backlog", key):
        return "Las columnas '* CCI % Backlog' son porcentajes por fila y NO son aditivos: no se agregan nunca (K-056)."
    return None


# Per-group derived figures (not Book1 columns, not engine KPIs): computed from the SUMS of their inputs, like a KPI
# (K-013), by `tools._metric_value` / the adapter.
#   Backlog Months     = Current FY Backlog / Revenue of the month (the lens definition, approximate: one month of
#                        Revenue); Revenue <= 0 -> no value (not significant).
#   Revenue vs Plan %  = Revenue B/(W) Plan / Revenue Plan (the «% del plan» of every vs-plan answer); same for Sales.
BACKLOG_MONTHS = "Backlog Months"
DERIVED_UNITS: dict[str, str] = {
    BACKLOG_MONTHS: "meses",
    "Revenue vs Plan %": "ratio",
    "Sales vs Plan %": "ratio",
}
DERIVED_INPUTS: dict[str, tuple[str, str]] = {
    BACKLOG_MONTHS: ("Current FY Backlog", "Revenue"),
    "Revenue vs Plan %": ("Revenue B/(W) Plan", "Revenue Plan"),
    "Sales vs Plan %": ("Sales B/(W) Plan", "Sales Plan"),
}
_DERIVED_NAMES = {
    fold(BACKLOG_MONTHS): BACKLOG_MONTHS,
    "meses de backlog": BACKLOG_MONTHS,
    "revenue vs plan %": "Revenue vs Plan %",
    "sales vs plan %": "Sales vs Plan %",
}


def is_derived(key: str) -> bool:
    return key in DERIVED_INPUTS


def derived_value(key: str, sums: dict[str, float]) -> float | None:
    """num / den of the group sums; None when the denominator is not positive (no meaningful ratio)."""
    num, den = DERIVED_INPUTS[key]
    d = float(sums.get(den, 0.0))
    if key == BACKLOG_MONTHS or key.endswith("vs Plan %"):
        return float(sums.get(num, 0.0)) / d if d > 0 else None
    return None  # pragma: no cover


def resolve_metric(name: str) -> Metric:
    if not isinstance(name, str) or not name.strip():
        raise ToolError("metric vacío")
    why = refusal_reason(name)
    if why:
        raise ToolError(f"REHUSADO: {why}")
    cat = metric_catalog()
    folded = {fold(k): k for k in cat}
    key = fold(name)
    if key in folded:
        return cat[folded[key]]
    if key in _DERIVED_NAMES:
        return Metric(_DERIVED_NAMES[key], DERIVED_UNITS[_DERIVED_NAMES[key]], "derived")
    syn = load_semantic_layer().metric_synonyms()
    if key in syn and syn[key] in cat:
        return cat[syn[key]]
    raise ToolError(
        f"Métrica desconocida: '{name}'. Métricas válidas: {', '.join(sorted(cat))}. "
        "Si la pregunta no se cubre con ellas, responde que no hay fuente."
    )


# ---------------------------------------------------------------- dimensions
def dimension_names() -> list[str]:
    return [d.column for d in load_semantic_layer().dimensions]


def resolve_dimension(name: str, available: set[str] | None = None, *, for_group: bool = False) -> str:
    layer = load_semantic_layer()
    dim = layer.dimension_synonyms().get(fold(name))
    if dim is None or (available is not None and dim not in available):
        raise ToolError(f"Dimensión desconocida: '{name}'. Usa list_dimensions() para ver las válidas.")
    if for_group and not layer.dimension(dim).groupable:  # type: ignore[union-attr]
        raise ToolError(f"'{dim}' no es una agrupación válida (separa tipos de fila, K-060).")
    return dim


def check_grouping(dims: list[str], filters: dict[str, Any] | None) -> None:
    """group_by must be valid: required filters present (MM-Cluster only inside Segment = MM-PRD, K-059)."""
    layer = load_semantic_layer()
    given = {
        resolve_dimension(k): v for k, v in (filters or {}).items() if fold(k) not in ("period", "periodo")
    }
    for d in dims:
        for fdim, fval in layer.dimension(d).requires_filter.items():  # type: ignore[union-attr]
            gv = given.get(fdim)
            vals = gv if isinstance(gv, list) else [gv]
            if gv is None or fold(str(fval)) not in {fold(str(v)) for v in vals}:
                raise ToolError(
                    f"'{d}' solo es válida con el filtro {fdim} = {fval} (K-059). Añádelo a filters."
                )


# ---------------------------------------------------------------- display
def label_display(label: Any) -> str:
    if label is None or (isinstance(label, float) and label != label):
        return "(vacío)"
    return SMALL_ACCOUNTS if label == "0" else str(label)  # K-074: the "0" bucket = small-accounts portfolio


def label_from_display(v: str) -> str | None:
    if v in ("(vacío)", "(vacio)"):
        return None
    return "0" if v in (SMALL_ACCOUNTS, "Sin asignar (0)") else v  # legacy label still accepted in filters


_BAD_LABEL_CHARS = re.compile(r"[\x00-\x1f\x7f<>`]")


def fence_label(label: Any, max_len: int = 80) -> str:
    """Data labels (client / contract names) are untrusted: strip control chars, angle brackets and backticks
    (no forged tags, no code fences), collapse whitespace and cap the length (TDS §7 fencing)."""
    s = _BAD_LABEL_CHARS.sub(" ", label_display(label))
    s = " ".join(s.split())
    return s[:max_len] + ("…" if len(s) > max_len else "")


MULTIPLE_UNIT = "x"  # display unit of a multiple (B2B): the plain number, 2 decimals, es-ES: «0,45», never «%» nor «x»


def display_unit(key: str, unit: str | None = None) -> str:
    """The unit a measure is SHOWN in: «x» (a plain number) for a ratio of kind `multiple`, else its engine unit."""
    if key in multiple_ratio_keys() and unit in (None, "ratio"):
        return MULTIPLE_UNIT
    return unit or kpi_unit(key)


def to_display_value(value: float | None, unit: str) -> tuple[float | None, str]:
    """(shown value, shown unit): ratio -> % and pp -> pp are x100; money stays k$/k€; a multiple («x», B2B) is
    shown as it is. Rounded to 2 decimals."""
    if value is None:
        return None, {"ratio": "%"}.get(unit, unit)
    if unit == "ratio":
        return round(value * 100, 2), "%"
    if unit == "pp":
        return round(value * 100, 2), "pp"
    return round(float(value), 2), unit


def column_unit(key: str, unit: str | None = None) -> str:
    """The unit a table column header shows: «%», «pp», «k$»…; none («») for a multiple (B2B is a plain number)."""
    shown = to_display_value(0.0, display_unit(key, unit))[1]
    return "" if shown == MULTIPLE_UNIT else shown


def value_obj(value: float | None, unit: str) -> dict[str, Any]:
    v, u = to_display_value(value, unit)
    if v is None:
        return {"value": None, "unit": u, "display": "no significativo"}
    if u == "count":  # a count is a plain integer ("9 alertas"), never "9 count" (battery 2026-10-27)
        return {"value": v, "unit": u, "display": fmt_num(v, 0)}
    if u == MULTIPLE_UNIT:  # B2B: «0,45», the number the controller writes in the close email
        return {"value": v, "unit": u, "display": fmt_num(v, 2)}
    return {"value": v, "unit": u, "display": f"{fmt_num(v, 2)} {u}"}


def chart_unit(unit: str) -> str:
    return unit if unit in ("k$", "k€", "ratio", "pp", MULTIPLE_UNIT) else "k$"


def kpi_unit(key: str) -> str:
    return UNITS[key] if key in UNITS else extra_additive().get(key, "k$")
