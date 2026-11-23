"""Effective configuration = versioned YAML default + latest overrides (data/config.sqlite).

Works on raw YAML dicts so the loaders (rules.py, signals.py, params) own their pydantic models and this
package never imports them (no cycles). `preview_overrides` layers hypothetical changes for the current
context only (dry run), without touching the store or any cache.

TRACE: REQ FR-09; ADR-0027
"""

from __future__ import annotations

import copy
import re
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Any

from app.config_store import catalog as K
from app.config_store.store import Key, get_store

_PREVIEW: ContextVar[dict[Key, Any] | None] = ContextVar("config_preview", default=None)
_CACHE: dict[tuple[Path, int], dict[str, dict[str, Any]]] = {}
_CACHE_LOCK = threading.Lock()
_NUM_UNIT = re.compile(r"-?\d[\d.]*(?:,\d+)? (%|pp|k\$)")


def config_version() -> int:
    """Monotonic id of the effective config (0 = YAML defaults). Cache keys that depend on thresholds include it."""
    return get_store().version() + (1_000_000 if _PREVIEW.get() else 0)


def cache_key() -> tuple[Path, int] | None:
    """Key under which a loader may cache a parsed effective config; None during a dry run (never cache)."""
    if _PREVIEW.get():
        return None
    st = get_store()
    return st.path, st.version()


def overrides() -> dict[Key, Any]:
    base = get_store().state()
    pv = _PREVIEW.get()
    return {**base, **pv} if pv else base


@contextmanager
def preview_overrides(extra: dict[Key, Any]) -> Iterator[None]:
    """Layer `extra` over the stored overrides for the current context (dry run)."""
    tok = _PREVIEW.set({**(_PREVIEW.get() or {}), **extra})
    try:
        yield
    finally:
        _PREVIEW.reset(tok)


# ---------------------------------------------------------------- formatting of a threshold inside a rule name
def _fmt_bound(v: float, unit: str) -> str:
    shown = v * 100 if unit in ("ratio", "pp") else v
    s = f"{abs(shown):,.1f}" if unit != "k$" else f"{abs(shown):,.0f}"
    s = s.replace(",", "_").replace(".", ",").replace("_", ".")
    if unit != "k$" and s.endswith(",0"):
        s = s[:-2]
    return ("-" if shown < 0 else "") + s


def _rename(name: str, metric: str, bound: float | None) -> str:
    """The rule names quote their threshold ("... < -5 % del plan"): keep that number in sync with the override."""
    if bound is None:
        return name
    unit = K.METRIC_UNIT[metric]
    label = "%" if unit == "ratio" else unit
    return _NUM_UNIT.sub(lambda m: f"{_fmt_bound(bound, unit)} {label}", name, count=1)


# ---------------------------------------------------------------- merges
def _merge_alerts(raw: dict[str, Any], ov: dict[Key, Any]) -> dict[str, Any]:
    out = copy.deepcopy(raw)
    for r in out["rules"]:
        rid = r["id"]
        get = lambda f, rid=rid: ov.get(("alert", rid, f), _MISSING)  # noqa: E731
        bands = r.setdefault("severity_bands", {})
        if (v := get("enabled")) is not _MISSING:
            r["enabled"] = bool(v)
        if (v := get("revisar")) is not _MISSING:
            direction = K.METRIC_DIRECTION[r["metric"]]
            old = r.get("threshold", {}).get(direction)
            r["threshold"] = {direction: v}
            bands["revisar"] = v
            if v != old:
                r["name"] = _rename(r["name"], r["metric"], v)
        if (v := get("alerta")) is not _MISSING:
            bands["alerta"] = v
        if (v := get("min_abs")) is not _MISSING:
            r["min_abs"] = v
        if (v := get("min_abs_note")) is not _MISSING:
            r["min_abs_note"] = v
        if (v := get("levels")) is not _MISSING:
            r["levels"] = list(v)
        val = get("validation")
        if val is not _MISSING and val:
            r["status"] = "active"  # engine: provisional = (status != "active")
            r["validated_by"], r["validated_at"], r["validated_note"] = val["by"], val["at"], val.get("note")
    live = [r for r in out["rules"] if r.get("enabled", True)]
    if live and all(r.get("status") == "active" for r in live):
        out["status"] = (
            "active"  # every live rule validated by the business: the book is no longer provisional
        )
    return out


def _merge_signals(raw: dict[str, Any], ov: dict[Key, Any]) -> dict[str, Any]:
    out = copy.deepcopy(raw)
    for s in out["signals"]:
        for i, cond in enumerate(K.signal_conditions(s)):
            key = ("signal", s["id"], K.signal_field(i))
            if key in ov:
                cond["value"] = ov[key]
    return out


def _merge_params(raw: dict[str, Any], ov: dict[Key, Any]) -> dict[str, Any]:
    out = copy.deepcopy(raw)
    for p in out["params"]:
        key = ("param", p["id"], "value")
        if key in ov:
            p["value"] = ov[key]
    return out


_MISSING = object()


def _effective(kind: str) -> dict[str, Any]:
    store = get_store()
    pv = _PREVIEW.get()
    fn, default = {
        "alerts": (_merge_alerts, K.default_alerts),
        "signals": (_merge_signals, K.default_signals),
        "params": (_merge_params, K.default_params),
    }[kind]
    if pv:
        return fn(default(), overrides())
    key = (store.path, store.version())
    with _CACHE_LOCK:
        bucket = _CACHE.setdefault(key, {})
        if kind not in bucket:
            bucket[kind] = fn(default(), store.state())
        if len(_CACHE) > 8:  # old versions are dead weight
            for k in [k for k in _CACHE if k != key][:-4]:
                _CACHE.pop(k, None)
        return bucket[kind]


def effective_alerts_raw() -> dict[str, Any]:
    """alerts.yaml with overrides applied (do not mutate)."""
    return _effective("alerts")


def effective_signals_raw() -> dict[str, Any]:
    return _effective("signals")


def effective_params() -> dict[str, float]:
    return {p["id"]: float(p["value"]) for p in _effective("params")["params"]}


def param(param_id: str) -> float:
    """One general parameter (GILC significance, long-tail threshold) as currently effective."""
    return effective_params()[param_id]
