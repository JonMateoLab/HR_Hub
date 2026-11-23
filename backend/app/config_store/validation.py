"""Server-side validation of proposed configuration changes. Messages are Spanish and field-specific.

A change is `{scope, target, field, value}`. Validation is done on the EFFECTIVE result (stored overrides +
the proposed changes), so cross-field rules (alerta more severe than revisar) hold whatever was edited.

TRACE: REQ FR-09; ADR-0027 (validación servidor)
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

from app.config_store import catalog as K
from app.config_store.effective import _fmt_bound, _merge_alerts, _merge_params, _merge_signals
from app.config_store.store import REASON_MIN, Key

NOTE_MAX = 300


@dataclass
class Issue:
    scope: str
    target: str
    field: str
    message: str

    def as_dict(self) -> dict[str, str]:
        return self.__dict__.copy()


@dataclass
class Result:
    errors: list[Issue] = field(default_factory=list)
    warnings: list[Issue] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def _num(v: Any) -> bool:
    return isinstance(v, int | float) and not isinstance(v, bool) and math.isfinite(v)


def _shown(v: float, unit: str) -> str:
    label = "%" if unit == "ratio" else unit
    return f"{_fmt_bound(v, unit)} {label}"


def _sig(x: float | None, unit: str) -> str:
    if x is None:
        return "sin límite"
    if unit == "x":  # a multiple (B2B): the plain number
        return f"{x:g}".replace(".", ",")
    return _shown(x, unit) if unit in ("ratio", "pp", "k$") else f"{x:g} {unit}"


def check_reason(reason: str | None) -> Issue | None:
    if len((reason or "").strip()) < REASON_MIN:
        return Issue("", "", "reason", f"Indica el motivo del cambio (mínimo {REASON_MIN} caracteres)")
    return None


def _rule_issues(r: dict[str, Any], touched: set[str], res: Result) -> None:
    rid, unit = r["id"], K.METRIC_UNIT[r["metric"]]
    direction = K.METRIC_DIRECTION[r["metric"]]
    bands = r.get("severity_bands", {})
    rev, alerta = bands.get("revisar"), bands.get("alerta")

    def err(f: str, msg: str) -> None:
        res.errors.append(Issue("alert", rid, f, msg))

    for f, v in (("revisar", rev), ("alerta", alerta)):
        if v is None:
            continue
        if not _num(v):
            err(f, "Debe ser un número")
        elif unit in ("ratio", "pp"):
            if not -1.0 <= v < 0.0 if direction == "lt" else not 0.0 < v <= 1.0:
                lim = "entre −100 % y 0 %" if direction == "lt" else "entre 0 % y 100 %"
                err(
                    f,
                    f"Fuera de rango: {'Alerta' if f == 'alerta' else 'Revisar'} debe estar {lim} ({'pp' if unit == 'pp' else 'del plan'})",
                )
        elif v < 0:  # k$ rules fire above the bound
            err(f, "Debe ser mayor o igual que 0 k$")
    if r.get("enabled", True) and rev is None:
        err("revisar", "Una regla activa necesita un umbral de Revisar")
    if _num(rev) and _num(alerta):
        worse = alerta < rev if direction == "lt" else alerta > rev
        if not worse:
            word = "menor" if direction == "lt" else "mayor"
            err(
                "alerta",
                f"Alerta debe ser estrictamente más severa que Revisar ({word} que {_shown(rev, unit)})",
            )
    ma = r.get("min_abs")
    if not _num(ma) or ma < 0:
        err("min_abs", "El mínimo en k$ debe ser un número mayor o igual que 0")
    note = r.get("min_abs_note")
    if note is not None and (not isinstance(note, str) or len(note) > NOTE_MAX):
        err("min_abs_note", f"La nota debe ser texto de hasta {NOTE_MAX} caracteres")
    levels = r.get("levels")
    allowed = K.allowed_levels()
    if not isinstance(levels, list) or not levels or not all(isinstance(x, str) for x in levels):
        err("levels", "Elige al menos un nivel donde evaluar la regla")
    else:
        bad = [x for x in levels if x not in allowed]
        if bad:
            err("levels", f"Nivel no permitido: {', '.join(bad)}. Permitidos: {', '.join(allowed)}")
        if len(set(levels)) != len(levels):
            err("levels", "Hay niveles repetidos")
        dup = [K.LEVEL_LABEL.get(x, x) for x in levels if x in K.DUPLICATING_LEVELS and "levels" in touched]
        if dup:
            res.warnings.append(
                Issue(
                    "alert",
                    rid,
                    "levels",
                    f"{', '.join(dup)} duplica(n) su nivel padre y suele generar ruido (S5)",
                )
            )


def _signal_issues(s: dict[str, Any], res: Result) -> None:
    for i, c in enumerate(K.signal_conditions(s)):
        f = K.signal_field(i)
        v = c["value"]
        lo, hi = K.SIGNAL_RANGE[c["metric"]]
        if not _num(v):
            res.errors.append(Issue("signal", s["id"], f, "Debe ser un número"))
        elif (lo is not None and v < lo) or (hi is not None and v > hi):
            unit = K.SIGNAL_UNIT[c["metric"]]
            rng = (
                f"entre {_sig(lo, unit)} y {_sig(hi, unit)}"
                if lo is not None and hi is not None
                else f"mayor o igual que {_sig(lo, unit)}"
            )
            res.errors.append(Issue("signal", s["id"], f, f"Fuera de rango: debe estar {rng}"))


def _param_issues(p: dict[str, Any], res: Result) -> None:
    v = p["value"]
    if not _num(v):
        res.errors.append(Issue("param", p["id"], "value", "Debe ser un número"))
    elif p.get("unit") == "cuentas" and v != int(v):
        res.errors.append(Issue("param", p["id"], "value", "Debe ser un número entero de cuentas"))
    elif not p["min"] <= v <= p["max"]:
        res.errors.append(
            Issue("param", p["id"], "value", f"Fuera de rango: entre {p['min']:g} y {p['max']:g}")
        )


def validate_changes(changes: list[dict[str, Any]], stored: dict[Key, Any]) -> Result:
    """`stored` = overrides already in the store; `changes` = [{scope,target,field,value}]."""
    res = Result()
    if not changes:
        res.errors.append(Issue("", "", "changes", "No hay cambios que guardar"))
        return res
    rules = {r["id"] for r in K.default_alerts()["rules"]}
    sigs = {s["id"]: len(K.signal_conditions(s)) for s in K.default_signals()["signals"]}
    params = {p["id"] for p in K.default_params()["params"]}
    proposed: dict[Key, Any] = {}
    touched: dict[tuple[str, str], set[str]] = {}
    for ch in changes:
        scope, target, fld = ch.get("scope"), ch.get("target"), ch.get("field")
        key = (str(scope), str(target), str(fld))
        known = (
            (scope == "alert" and target in rules and fld in K.ALERT_FIELDS)
            or (
                scope == "signal"
                and target in sigs
                and fld in [K.signal_field(i) for i in range(sigs[target])]
            )
            or (scope == "param" and target in params and fld == "value")
        )
        if not known:
            res.errors.append(Issue(str(scope), str(target), str(fld), "Campo no editable"))
            continue
        proposed[key] = ch.get("value")
        touched.setdefault((str(scope), str(target)), set()).add(str(fld))
    if res.errors:
        return res
    ov = {**stored, **proposed}
    for (scope, target), flds in touched.items():
        if scope == "alert":
            r = next(x for x in _merge_alerts(K.default_alerts(), ov)["rules"] if x["id"] == target)
            _rule_issues(r, flds, res)
        elif scope == "signal":
            s = next(x for x in _merge_signals(K.default_signals(), ov)["signals"] if x["id"] == target)
            _signal_issues(s, res)
        else:
            p = next(x for x in _merge_params(K.default_params(), ov)["params"] if x["id"] == target)
            _param_issues(p, res)
    return res
