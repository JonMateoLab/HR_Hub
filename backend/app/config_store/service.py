"""Configuration use cases: snapshot, save, business validation, revert and restore defaults.

Every write is validated server-side, needs a reason (>= 10 chars) and lands as one new version in the
append-only store. Nothing here touches formulas, units, mappings or data.

TRACE: REQ FR-09; ADR-0027
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from app.config_store import catalog as K
from app.config_store.effective import (
    effective_alerts_raw,
    effective_params,
    effective_signals_raw,
    overrides,
)
from app.config_store.store import REASON_MIN, Change, ConfigStore, get_store
from app.config_store.validation import Issue, Result, check_reason, validate_changes

TARGET_ALERTS_PER_LENS = {"min": 3, "max": 10}  # 06-EVALUATION S5, shown as context only
BUSINESS_FIELDS = {
    "enabled",
    "revisar",
    "alerta",
    "min_abs",
    "levels",
}  # a change here voids a business validation


class ConfigError(ValueError):
    """Rejected change: carries the field-specific Spanish issues."""

    def __init__(self, issues: list[Issue]):
        super().__init__("; ".join(i.message for i in issues))
        self.issues = issues


def _rule_values(r: dict[str, Any]) -> dict[str, Any]:
    b = r.get("severity_bands", {})
    return {
        "enabled": bool(r.get("enabled", True)),
        "revisar": b.get("revisar"),
        "alerta": b.get("alerta"),
        "min_abs": r.get("min_abs", 0.0),
        "min_abs_note": r.get("min_abs_note"),
        "levels": list(r.get("levels", [])),
    }


def _validation_of(r: dict[str, Any]) -> dict[str, Any] | None:
    return (
        {"by": r["validated_by"], "at": r["validated_at"], "note": r.get("validated_note")}
        if r.get("validated_by")
        else None
    )


def _rules(raw: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {r["id"]: r for r in raw["rules"]}


def current_value(scope: str, target: str, fld: str) -> Any:
    if scope == "alert":
        r = _rules(effective_alerts_raw())[target]
        return _validation_of(r) if fld == "validation" else _rule_values(r)[fld]
    if scope == "signal":
        s = next(x for x in effective_signals_raw()["signals"] if x["id"] == target)
        return K.signal_conditions(s)[int(fld[1:])]["value"]
    return effective_params()[target]


def default_value(scope: str, target: str, fld: str) -> Any:
    if scope == "alert":
        if fld == "validation":
            return None
        return _rule_values(_rules(K.default_alerts())[target])[fld]
    if scope == "signal":
        s = next(x for x in K.default_signals()["signals"] if x["id"] == target)
        return K.signal_conditions(s)[int(fld[1:])]["value"]
    return next(p for p in K.default_params()["params"] if p["id"] == target)["value"]


def target_fields(scope: str, target: str) -> list[str]:
    if scope == "alert":
        return [*K.ALERT_FIELDS, "validation"]
    if scope == "signal":
        s = next(x for x in K.default_signals()["signals"] if x["id"] == target)
        return [K.signal_field(i) for i in range(len(K.signal_conditions(s)))]
    return ["value"]


def _norm(fld: str, v: Any) -> Any:
    if fld == "levels" and isinstance(v, list | tuple):
        return list(v)
    if fld == "enabled":
        return v
    if isinstance(v, int | float) and not isinstance(v, bool):
        return float(v)
    return v


class ConfigService:
    def __init__(self, store: ConfigStore | None = None):
        self._store = store

    @property
    def store(self) -> ConfigStore:
        return self._store or get_store()

    # ------------------------------------------------------------------ plan a change set (no write)
    def plan(self, changes: list[dict[str, Any]]) -> tuple[Result, list[Change]]:
        """Validate and expand `changes` into store rows (before/after, plus auto-invalidation of validations)."""
        res = validate_changes(changes, self.store.state())
        if not res.ok:
            return res, []
        rows: list[Change] = []
        voided: set[str] = set()
        for ch in changes:
            scope, target, fld = ch["scope"], ch["target"], ch["field"]
            after = _norm(fld, ch.get("value"))
            before = current_value(scope, target, fld)
            if before == after:
                continue
            rows.append(Change(scope, target, fld, before, after, "edit"))
            if scope == "alert" and fld in BUSINESS_FIELDS and current_value(scope, target, "validation"):
                voided.add(target)
        for t in sorted(voided):
            rows.append(
                Change("alert", t, "validation", current_value("alert", t, "validation"), None, "invalidate")
            )
        if not rows:
            res.errors.append(Issue("", "", "changes", "Los valores propuestos ya son los vigentes"))
        return res, rows

    def save(self, changes: list[dict[str, Any]], reason: str, user: str) -> int:
        issues: list[Issue] = []
        if r := check_reason(reason):
            issues.append(r)
        res, rows = self.plan(changes)
        issues += res.errors
        if issues:
            raise ConfigError(issues)
        return self.store.append(rows, user=user, reason=reason)

    # ------------------------------------------------------------------ business validation
    def mark_validated(self, rule_id: str, by: str, note: str, user: str) -> int:
        issues: list[Issue] = []
        rules = _rules(effective_alerts_raw())
        if rule_id not in rules:
            raise ConfigError([Issue("alert", rule_id, "validation", "Regla desconocida")])
        r = rules[rule_id]
        if len((by or "").strip()) < 2:
            issues.append(Issue("alert", rule_id, "by", "Indica quién valida (nombre y apellido)"))
        if len((note or "").strip()) < REASON_MIN:
            issues.append(
                Issue(
                    "alert", rule_id, "note", f"Indica la nota de validación (mínimo {REASON_MIN} caracteres)"
                )
            )
        if not r.get("enabled", True) or r.get("severity_bands", {}).get("revisar") is None:
            issues.append(
                Issue(
                    "alert", rule_id, "validation", "Una regla desactivada o sin umbral no se puede validar"
                )
            )
        if issues:
            raise ConfigError(issues)
        val = {"by": by.strip(), "at": datetime.now(UTC).date().isoformat(), "note": note.strip()}
        row = Change("alert", rule_id, "validation", _validation_of(r), val, "validate")
        return self.store.append([row], user=user, reason=f"Validado por {val['by']}: {val['note']}")

    # ------------------------------------------------------------------ revert / restore defaults
    def _target_rows(self, scope: str, target: str, wanted: dict[str, Any], kind: str) -> list[Change]:
        return [
            Change(scope, target, f, current_value(scope, target, f), v, kind)
            for f, v in wanted.items()
            if current_value(scope, target, f) != v
        ]

    def _write_target(
        self, scope: str, target: str, wanted: dict[str, Any], kind: str, reason: str, user: str
    ) -> int:
        issues: list[Issue] = [r] if (r := check_reason(reason)) else []
        rows = self._target_rows(scope, target, wanted, kind)
        if not rows and not issues:
            issues.append(Issue(scope, target, "changes", "Ya está en esos valores"))
        edits = [
            {"scope": scope, "target": target, "field": c.field, "value": c.after}
            for c in rows
            if c.field != "validation"
        ]
        if edits:
            issues += validate_changes(edits, self.store.state()).errors
        if issues:
            raise ConfigError(issues)
        return self.store.append(rows, user=user, reason=reason)

    def revert(self, scope: str, target: str, version: int, reason: str, user: str) -> int:
        """Set `target` back to its values as of `version` (the latest rows with version <= `version`)."""
        if not self.store.history(scope, target) or not any(
            h.version == version for h in self.store.history(scope, target)
        ):
            raise ConfigError([Issue(scope, target, "version", "Esa versión no existe para este elemento")])
        at = self.store.state(upto_version=version)
        wanted = {
            f: at.get((scope, target, f), default_value(scope, target, f))
            for f in target_fields(scope, target)
        }
        return self._write_target(scope, target, wanted, "revert", reason, user)

    def reset(self, scope: str, target: str, reason: str, user: str) -> int:
        wanted = {f: default_value(scope, target, f) for f in target_fields(scope, target)}
        return self._write_target(scope, target, wanted, "reset", reason, user)

    # ------------------------------------------------------------------ read models
    def _meta(self, scope: str, target: str) -> tuple[list[str], dict[str, Any] | None, int]:
        hist = self.store.history(scope, target)
        over = sorted({h.field for h in hist})
        last = (
            {"version": hist[0].version, "user": hist[0].user, "at": hist[0].at, "reason": hist[0].reason}
            if hist
            else None
        )
        return over, last, len({h.version for h in hist})

    def snapshot(self) -> dict[str, Any]:
        ov = overrides()
        raw = effective_alerts_raw()
        defaults = _rules(K.default_alerts())
        rules = []
        for r in raw["rules"]:
            d = defaults[r["id"]]
            cur, dflt = _rule_values(r), _rule_values(d)
            _, last, n_versions = self._meta("alert", r["id"])
            rules.append({
                "id": r["id"], "name": r["name"], "default_name": d["name"], "metric": r["metric"],
                "metric_label": K.METRIC_LABEL[r["metric"]], "unit": K.METRIC_UNIT[r["metric"]],
                "direction": K.METRIC_DIRECTION[r["metric"]], "card": r.get("card"),
                **cur, "defaults": dflt,
                "overridden": [f for f in K.ALERT_FIELDS if cur[f] != dflt[f]],
                "disabled_reason": r.get("disabled_reason"), "status": r.get("status", "provisional"),
                "validation": _validation_of(r), "last_change": last, "versions": n_versions,
            })  # fmt: skip
        sigs = []
        for s in effective_signals_raw()["signals"]:
            d = next(x for x in K.default_signals()["signals"] if x["id"] == s["id"])
            conds = []
            for i, (c, dc) in enumerate(zip(K.signal_conditions(s), K.signal_conditions(d), strict=True)):
                lo, hi = K.SIGNAL_RANGE[c["metric"]]
                conds.append({
                    "field": K.signal_field(i), "metric": c["metric"], "metric_label": K.SIGNAL_METRIC_LABEL[c["metric"]],
                    "op": c["op"], "value": c["value"], "default": dc["value"], "unit": K.SIGNAL_UNIT[c["metric"]],
                    "min": lo, "max": hi,
                })  # fmt: skip
            _, last, n_versions = self._meta("signal", s["id"])
            sigs.append({
                "id": s["id"], "label": s["label"], "applies_to": s["applies_to"], "severity": s["severity"],
                "conditions": conds, "overridden": [c["field"] for c in conds if c["value"] != c["default"]],
                "status": s.get("status", "provisional"), "last_change": last, "versions": n_versions,
            })  # fmt: skip
        params = []
        for p in _merged_params():
            _, last, n_versions = self._meta("param", p["id"])
            params.append({**p, "default": next(d for d in K.default_params()["params"] if d["id"] == p["id"])["value"],
                           "last_change": last, "versions": n_versions})  # fmt: skip
        for p in params:
            p["overridden"] = p["value"] != p["default"]
        return {
            "version": self.store.version(),
            "source": "config/alerts.yaml · config/signals.yaml · config/params.yaml + data/config.sqlite",
            "target_alerts_per_lens": TARGET_ALERTS_PER_LENS,
            "levels": [
                {
                    "id": lv,
                    "label": K.LEVEL_LABEL.get(lv, lv),
                    "duplicates_parent": lv in K.DUPLICATING_LEVELS,
                }
                for lv in K.allowed_levels()
            ],
            "alerts": rules,
            "signals": sigs,
            "params": params,
            "overrides_count": len([k for k in ov]),
        }

    def history(self, scope: str | None = None, target: str | None = None) -> list[dict[str, Any]]:
        return [h.as_dict() for h in self.store.history(scope, target)]


def _merged_params() -> list[dict[str, Any]]:
    vals = effective_params()
    return [{**p, "value": vals[p["id"]]} for p in K.default_params()["params"]]
