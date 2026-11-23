"""Configuration panel API (ADR-0027): effective thresholds, dry run, save, business validation, history, revert.

Admin-only (config/users.yaml, SPP_ADMINS; Entra group on Azure): a viewer gets 403 on every endpoint here.
Business parameters only: never formulas, units, mappings or data.

TRACE: REQ FR-09; ADR-0027
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request

from app.api import lenses as L
from app.api import schemas as S
from app.api.deps import get_state
from app.api.identity import User, require_admin
from app.api.state import NoLoadError
from app.config_store import preview_overrides
from app.config_store.service import TARGET_ALERTS_PER_LENS, ConfigError, ConfigService

router = APIRouter(prefix="/api/config", dependencies=[Depends(require_admin)])

LIST_CAP = 40  # alerts listed per side and lens in a preview (counts are always complete)


def _svc() -> ConfigService:
    return ConfigService()


def _unprocessable(e: ConfigError) -> HTTPException:
    return HTTPException(422, {"errors": [i.as_dict() for i in e.issues]})


def _drop_caches(request: Request) -> None:
    """Lens pages cache their alerts / signals / cards: drop them so the new thresholds apply at once.
    (Hook for lenses.py: include config_store.config_version() in the cached_lens key to make this implicit.)"""
    st = get_state(request)
    with st.lock:
        st._lens.clear()


def _alert_ref(a: Any) -> dict[str, Any]:
    return {
        "id": a.id,
        "rule_id": a.id.split(":")[1] if ":" in a.id else a.id,
        "rule": a.rule,
        "location": a.location or a.path,
        "severity": a.severity,
    }


def _lens_delta(lens_id: str, label: str, now: list[Any], new: list[Any]) -> dict[str, Any]:
    a0, a1 = {a.id: a for a in now}, {a.id: a for a in new}
    appear = [_alert_ref(a1[i]) for i in a1 if i not in a0]
    gone = [_alert_ref(a0[i]) for i in a0 if i not in a1]
    moved = [
        {**_alert_ref(a1[i]), "from": a0[i].severity, "to": a1[i].severity}
        for i in a1
        if i in a0 and a0[i].severity != a1[i].severity
    ]
    return {
        "lens": lens_id,
        "label": label,
        "now": len(now),
        "proposed": len(new),
        "appear": appear[:LIST_CAP],
        "disappear": gone[:LIST_CAP],
        "severity_changed": moved[:LIST_CAP],
        "appear_total": len(appear),
        "disappear_total": len(gone),
        "severity_changed_total": len(moved),
    }


@router.get("")
def get_config() -> dict[str, Any]:
    """Effective config + YAML defaults + business status, per rule / signal / general parameter."""
    return _svc().snapshot()


@router.get("/history")
def get_history(scope: str | None = None, target: str | None = None) -> dict[str, Any]:
    return {"history": _svc().history(scope, target)}


@router.post("/preview")
def preview(body: S.ConfigPreviewRequest, request: Request) -> dict[str, Any]:
    """Dry run: alert count per lens now vs with the proposed change, and which alerts appear / disappear."""
    changes = [c.model_dump() for c in body.changes]
    res, rows = _svc().plan(changes)
    out: dict[str, Any] = {
        "valid": res.ok,
        "errors": [i.as_dict() for i in res.errors],
        "warnings": [i.as_dict() for i in res.warnings],
        "target_alerts_per_lens": TARGET_ALERTS_PER_LENS,
        "lenses": [],
        "invalidates_validation": sorted({r.target for r in rows if r.kind == "invalidate"}),
        "note": None,
    }
    if not res.ok:
        return out
    if not any(r.scope == "alert" for r in rows):
        out["note"] = (
            "Este cambio no modifica las alertas: se aplica a señales o parámetros generales de las lentes."
        )
        return out
    extra = {(r.scope, r.target, r.field): r.after for r in rows}
    state = get_state(request)
    try:
        state.current()
    except NoLoadError:
        out["note"] = "No hay una carga activa: no se puede calcular el impacto sobre los datos."
        return out
    for lid, ld in L.load_lenses().items():
        try:
            built = L.build_lens(state, lid, {})
        except LookupError:
            continue
        with preview_overrides(extra):
            proposed = L._alerts(state, built)
        out["lenses"].append(_lens_delta(lid, ld.label, built.alerts, proposed))
    return out


@router.post("/save")
def save(body: S.ConfigSaveRequest, request: Request, user: User = Depends(require_admin)) -> dict[str, Any]:
    try:
        version = _svc().save([c.model_dump() for c in body.changes], body.reason, user.user)
    except ConfigError as e:
        raise _unprocessable(e) from e
    _drop_caches(request)
    return {"version": version, "config": _svc().snapshot()}


@router.post("/alerts/{rule_id}/validate")
def validate_rule(
    rule_id: str, body: S.ConfigValidateRequest, request: Request, user: User = Depends(require_admin)
) -> dict[str, Any]:
    """Mark a rule "Validado por <nombre> · <fecha>": its provisional badge disappears across the app."""
    try:
        version = _svc().mark_validated(rule_id, body.by, body.note, user.user)
    except ConfigError as e:
        raise _unprocessable(e) from e
    _drop_caches(request)
    return {"version": version, "config": _svc().snapshot()}


@router.post("/revert")
def revert(
    body: S.ConfigRevertRequest, request: Request, user: User = Depends(require_admin)
) -> dict[str, Any]:
    """Back to a previous version of one rule / signal / parameter, or (version null) to the YAML defaults."""
    try:
        if body.version is None:
            version = _svc().reset(body.scope, body.target, body.reason, user.user)
        else:
            version = _svc().revert(body.scope, body.target, body.version, body.reason, user.user)
    except ConfigError as e:
        raise _unprocessable(e) from e
    _drop_caches(request)
    return {"version": version, "config": _svc().snapshot()}
