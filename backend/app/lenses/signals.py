"""Signals evaluator (config/signals.yaml): deterministic rules over a subject's metrics.

A subject (account, cluster, block) is a dict of named metrics; a signal is `all`/`any` of comparisons over
those names plus a detail template. A new signal is a YAML entry: this module never names a signal id.
Labelled "señal, no predicción" and `provisional` (thresholds are not validated by the business).

TRACE: REQ FR-09; ADR-0026; docs/design/16-LENS-DESIGNS.md (Señales)
"""

from __future__ import annotations

import operator
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field

from app import config_store as CS
from app.agents.consulta import catalog as C
from app.agents.diagnostico.engine import fmt_num
from app.api.lens_models import SignalHit
from app.paths import CONFIG_DIR

SIGNALS_YAML = CONFIG_DIR / "signals.yaml"
OPS: dict[str, Callable[[float, float], bool]] = {
    "<": operator.lt,
    "<=": operator.le,
    ">": operator.gt,
    ">=": operator.ge,
    "==": operator.eq,
}
# metric -> display unit (k$ | ratio | pp | months | x = a multiple, shown as the plain number)
METRIC_UNITS: dict[str, str] = {
    "cci_pct": "ratio",
    "cci_bw_plan_pp": "pp",
    "b2b": C.display_unit("B2B"),  # a multiple: the plain number (0,50), never a % (ISSUE-181)
    "backlog_months": "months",
    "missing_rev": "k$",
    "rev_gilc": "ratio",
    "top3_share": "ratio",
    "top5_share": "ratio",
    "revenue": "k$",
    "rev_bw_plan_pct": "ratio",
}
# How a condition reads in a hit's `reason` ("Revenue −23,7 % vs plan (umbral −5,0 %)"); {v} = the figure with unit.
METRIC_REASON: dict[str, str] = {
    "cci_pct": "CCI% {v}",
    "cci_bw_plan_pp": "CCI% {v} vs plan",
    "b2b": "B2B {v}",
    "backlog_months": "Backlog {v}",
    "missing_rev": "Missing Rev {v}",
    "rev_gilc": "Rev GILC% {v}",
    "top3_share": "Las 3 primeras cuentas {v} del Revenue",
    "top5_share": "Las 5 primeras cuentas {v} del Revenue",
    "revenue": "Revenue {v}",
    "rev_bw_plan_pct": "Revenue {v} vs plan",
}


class Condition(BaseModel):
    metric: str
    op: str
    value: float


class SignalDef(BaseModel):
    id: str
    label: str
    applies_to: list[str]
    severity: str = "REVISAR"
    all: list[Condition] = Field(default_factory=list)
    any: list[Condition] = Field(default_factory=list)
    detail: str


class SignalBook(BaseModel):
    version: int
    status: str
    disclaimer: str
    months_basis: str
    signals: list[SignalDef]

    def for_subject(self, subject: str) -> list[SignalDef]:
        return [s for s in self.signals if subject in s.applies_to]


def _parse(raw: dict[str, Any]) -> SignalBook:
    book = SignalBook.model_validate(raw)
    for s in book.signals:
        for c in [*s.all, *s.any]:
            if c.op not in OPS:
                raise ValueError(f"signal {s.id}: unknown operator {c.op!r}")
            if c.metric not in METRIC_UNITS:
                raise ValueError(f"signal {s.id}: unknown metric {c.metric!r}")
    return book


@lru_cache(maxsize=4)
def _load_yaml(path: Path) -> SignalBook:
    return _parse(yaml.safe_load(path.read_text(encoding="utf-8")))


_EFFECTIVE: dict[tuple, SignalBook] = {}


def load_signals(path: Path | None = None) -> SignalBook:
    """Signals in force: signals.yaml plus the thresholds overridden from /config (ADR-0027).

    An explicit `path` reads that YAML as is; dry runs (preview) are never cached."""
    if path is not None:
        return _load_yaml(path)
    key = CS.cache_key()
    if key is None:
        return _parse(CS.effective_signals_raw())
    if key not in _EFFECTIVE:
        if len(_EFFECTIVE) > 8:
            _EFFECTIVE.clear()
        _EFFECTIVE[key] = _parse(CS.effective_signals_raw())
    return _EFFECTIVE[key]


def display(metric: str, value: float | None) -> str:
    """The figure with its unit, as shown anywhere else in the portal."""
    unit = METRIC_UNITS[metric]
    if unit == "months":
        return "sin dato" if value is None else f"{fmt_num(value, 1)} meses"
    return C.value_obj(value, unit)["display"]


def _holds(cond: Condition, metrics: dict[str, float | None]) -> bool:
    v = metrics.get(cond.metric)
    return v is not None and OPS[cond.op](v, cond.value)


def triggered(sig: SignalDef, metrics: dict[str, float | None]) -> bool:
    ok_all = all(_holds(c, metrics) for c in sig.all) if sig.all else True
    ok_any = any(_holds(c, metrics) for c in sig.any) if sig.any else True
    return bool((sig.all or sig.any) and ok_all and ok_any)


class _Fmt(dict):
    def __missing__(self, key: str) -> str:
        return "(sin dato)"


def _detail(sig: SignalDef, metrics: dict[str, float | None]) -> str:
    vals = _Fmt({m: display(m, metrics.get(m)) for m in METRIC_UNITS})
    for i, c in enumerate([*sig.all, *sig.any]):
        vals[f"t{i}"] = display(c.metric, c.value)
    return sig.detail.format_map(vals)


def _reason(sig: SignalDef, metrics: dict[str, float | None]) -> str:
    """Why the signal fired: each condition that holds, with the figure and its threshold (one definition of 'weak')."""
    held = [c for c in [*sig.all, *sig.any] if _holds(c, metrics)]
    return " y ".join(
        f"{METRIC_REASON[c.metric].format(v=display(c.metric, metrics.get(c.metric)))} "
        f"(umbral {display(c.metric, c.value)})"
        for c in held
    )


def evaluate(
    subject: str, metrics: dict[str, float | None], book: SignalBook | None = None
) -> list[SignalHit]:
    """Signals of `subject` ('account' | 'cluster' | 'block') that hold for `metrics`, in YAML order."""
    book = book or load_signals()
    return [
        SignalHit(
            id=s.id,
            label=s.label,
            severity=s.severity,  # type: ignore[arg-type]
            detail=_detail(s, metrics),
            reason=_reason(s, metrics),
            disclaimer=book.disclaimer,
            status=book.status,
        )
        for s in book.for_subject(subject)
        if triggered(s, metrics)
    ]


@dataclass(frozen=True)
class SignalTally:
    id: str
    label: str
    count: int
    subjects: list[str]


def tally(hits: list[tuple[str, list[SignalHit]]], book: SignalBook | None = None) -> list[SignalTally]:
    """(subject label, hits) pairs -> count per signal id, every defined signal listed (0 included)."""
    book = book or load_signals()
    out = []
    for s in book.signals:
        who = [lab for lab, hs in hits if any(h.id == s.id for h in hs)]
        out.append(SignalTally(s.id, s.label, len(who), who))
    return out


def metrics_of(
    sums: dict[str, float], kpis: dict[str, float | None], gilc_significant: bool | None = None
) -> dict[str, float | None]:
    """The signal metric catalogue for a node (sums + kpis of an engine ViewNode)."""
    rev = float(sums.get("Revenue", 0.0) or 0.0)
    backlog = float(sums.get("Current FY Backlog", 0.0) or 0.0)
    gilc = kpis.get("Rev GILC%")
    bw = sums.get("Revenue B/(W) Plan")
    # B/(W) = actual - plan (standard variant, same as the alerts)
    plan = rev - float(bw) if bw is not None else 0.0
    return {
        "rev_bw_plan_pct": (float(bw) / plan) if bw is not None and plan > 0 else None,
        "cci_pct": kpis.get("CCI%"),
        "cci_bw_plan_pp": kpis.get("CCI% B/(W) Plan"),
        "b2b": kpis.get("B2B"),
        "backlog_months": (backlog / rev) if rev > 0 else None,
        "missing_rev": float(sums.get("Missing Revenues", 0.0) or 0.0),
        "rev_gilc": gilc if gilc_significant else None,
        "revenue": rev,
    }


def ratio(a: float, b: float) -> Any:
    return a / b if b else None


def lower_bound(metric: str, book: SignalBook | None = None) -> float | None:
    """The `<` threshold a signal uses on `metric` (heatmap / forward cells reuse it: one definition of 'weak')."""
    for s in (book or load_signals()).signals:
        for c in [*s.all, *s.any]:
            if c.metric == metric and c.op in ("<", "<="):
                return c.value
    return None
