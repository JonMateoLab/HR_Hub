"""Notifications inbox (ADR-0033): list + unread count, read / read-all / dismiss, preferences.

Every call is for the authenticated user (identity from the server, never from the request). Listing evaluates the
current load's ALERTA findings and creates the user's not-yet-seen items once (idempotent): there is no scheduler,
no digest, no reminder.

TRACE: REQ FR-15; ADR-0033; ADR-0009 (identity)
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.api import inbox_schemas as S
from app.api.deps import get_state
from app.api.identity import User, current_user
from app.api.state import AppState, NoLoadError
from app.inbox import perimeter as P
from app.inbox import service as svc
from app.inbox.store import InboxStore, StoredItem
from app.paths import DATA_DIR

router = APIRouter(prefix="/api/inbox")
_RULE_ID = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")


def inbox_db_path(state: AppState) -> Path:
    return Path(
        getattr(state, "inbox_db", None) or os.environ.get("SPP_INBOX_DB") or DATA_DIR / "inbox.sqlite"
    )


def get_store(request: Request) -> InboxStore:
    state = get_state(request)
    path = inbox_db_path(state)
    cached = state.__dict__.get("_inbox_store")
    if cached is None or cached.path != path:
        cached = state.__dict__["_inbox_store"] = InboxStore(path)
    return cached


def _login(user: User) -> str:
    return user.user.lower()


def _perimeter(store: InboxStore, login: str) -> tuple[list[str], list[str]]:
    allowed = P.granted_perimeter(login)
    return allowed, P.effective(allowed, store.get_prefs(login).perimeter)


def _sync(
    state: AppState, store: InboxStore, login: str, perimeter: list[str]
) -> tuple[str | None, str | None]:
    """Creates the user's new items for the current load; returns (load_id, period_label) or (None, None) without a load."""
    if not perimeter or not state.has_load():
        return (state.current().load_id, state.current().period_label) if state.has_load() else (None, None)
    try:
        d = state.current()
        svc.sync(store, login, d.load_id, d.period_label, svc.candidates(state), perimeter)
        return d.load_id, d.period_label
    except NoLoadError:
        return None, None


def _out(it: StoredItem) -> S.InboxItem:
    p = it.payload
    return S.InboxItem(
        id=it.id, alert_id=it.alert_id, rule_id=it.rule_id, rule=p["rule"], severity=p["severity"],
        location=p.get("location"), path=p.get("path", ""), block=p.get("block"), lenses=p.get("lens_ids", []),
        detail=p.get("detail", ""), drill_link=p.get("drill_link", ""), load_id=it.load_id,
        period_label=it.period_label, status=it.status, created_at=it.created_at, read_at=it.read_at,
    )  # fmt: skip


@router.get("", response_model=S.InboxResponse)
def get_inbox(
    request: Request,
    status: Literal["active", "unread", "read", "dismissed", "all"] = "active",
    rule: str | None = None,
    block: str | None = None,
    limit: int = Query(50, ge=1, le=500),
    user: User = Depends(current_user),
    store: InboxStore = Depends(get_store),
) -> S.InboxResponse:
    state, login = get_state(request), _login(user)
    _, perimeter = _perimeter(store, login)
    load_id, label = _sync(state, store, login, perimeter)
    items = svc.visible_items(store, login, perimeter, status=status, rule=rule, block=block)
    return S.InboxResponse(
        items=[_out(i) for i in items[:limit]], unread_count=svc.unread_count(store, login, perimeter),
        total=len(items), load_id=load_id, period_label=label,
    )  # fmt: skip


def _ack(store: InboxStore, login: str, updated: int) -> S.InboxAck:
    _, perimeter = _perimeter(store, login)
    return S.InboxAck(unread_count=svc.unread_count(store, login, perimeter), updated=updated)


@router.post("/read-all", response_model=S.InboxAck)
def read_all(user: User = Depends(current_user), store: InboxStore = Depends(get_store)) -> S.InboxAck:
    login = _login(user)
    _, perimeter = _perimeter(store, login)
    unread = svc.visible_items(store, login, perimeter, status="unread")
    return _ack(store, login, store.set_status(login, [i.id for i in unread], "read"))


@router.post("/unread-all", response_model=S.InboxAck)
def unread_all(user: User = Depends(current_user), store: InboxStore = Depends(get_store)) -> S.InboxAck:
    """Demo aid (admin only): the caller's own read items go back to unread, so the badge can be shown again."""
    if user.role != "admin":
        raise HTTPException(403, "Solo los administradores pueden marcar todo como no leído")
    login = _login(user)
    _, perimeter = _perimeter(store, login)
    read = svc.visible_items(store, login, perimeter, status="read")
    return _ack(store, login, store.set_status(login, [i.id for i in read], "unread"))


def _set(
    item_id: str, status: Literal["read", "unread", "dismissed"], user: User, store: InboxStore
) -> S.InboxAck:
    login = _login(user)
    n = store.set_status(login, [item_id], status)
    if n == 0:
        raise HTTPException(404, "Aviso desconocido")
    return _ack(store, login, n)


@router.post("/{item_id}/read", response_model=S.InboxAck)
def read_one(
    item_id: str, user: User = Depends(current_user), store: InboxStore = Depends(get_store)
) -> S.InboxAck:
    return _set(item_id, "read", user, store)


@router.post("/{item_id}/unread", response_model=S.InboxAck)
def unread_one(
    item_id: str, user: User = Depends(current_user), store: InboxStore = Depends(get_store)
) -> S.InboxAck:
    return _set(item_id, "unread", user, store)


@router.post("/{item_id}/dismiss", response_model=S.InboxAck)
def dismiss_one(
    item_id: str, user: User = Depends(current_user), store: InboxStore = Depends(get_store)
) -> S.InboxAck:
    return _set(item_id, "dismissed", user, store)


# ---------------------------------------------------------------------- preferences
def _options(allowed: list[str]) -> list[S.PerimeterOption]:
    from app.api import lenses as L

    if "all" not in allowed:
        return [S.PerimeterOption(value=e, label=_label(e)) for e in allowed]
    ld = L.load_lenses()
    out = [S.PerimeterOption(value="all", label="Todo SPP")]
    out += [S.PerimeterOption(value=f"lens:{k}", label=f"Lente {v.label}") for k, v in ld.items()]
    out += [S.PerimeterOption(value=f"block:{b}", label=f"Bloque {b}") for b in ld["responsable"].block_order]
    return out


def _label(entry: str) -> str:
    if entry == "all":
        return "Todo SPP"
    kind, value = entry.split(":", 1)
    return {"lens": "Lente", "block": "Bloque", "cluster": "Cluster", "client": "Cliente", "path": "Ruta"}[
        kind
    ] + f" {value}"


def _prefs_out(store: InboxStore, login: str) -> S.InboxPreferences:
    allowed, perimeter = _perimeter(store, login)
    prefs = store.get_prefs(login)
    names = {i.rule_id: i.payload.get("rule", i.rule_id) for i in store.list_items(login)}
    return S.InboxPreferences(
        perimeter=perimeter, allowed_perimeter=allowed, perimeter_options=_options(allowed),
        muted_rules=prefs.muted_rules, rule_names={r: names[r] for r in prefs.muted_rules if r in names},
        email_digest=prefs.email_digest,
    )  # fmt: skip


@router.get("/preferences", response_model=S.InboxPreferences)
def get_preferences(
    user: User = Depends(current_user), store: InboxStore = Depends(get_store)
) -> S.InboxPreferences:
    return _prefs_out(store, _login(user))


@router.put("/preferences", response_model=S.InboxPreferences)
def put_preferences(
    body: S.InboxPreferencesUpdate, user: User = Depends(current_user), store: InboxStore = Depends(get_store)
) -> S.InboxPreferences:
    login, sent = _login(user), body.model_fields_set
    changes: dict = {}
    if "perimeter" in sent:
        if body.perimeter is None:
            changes["perimeter"] = None
        else:
            try:
                chosen = P.parse_entries(body.perimeter)
            except ValueError as e:
                raise HTTPException(422, str(e)) from e
            if not P.is_within(P.granted_perimeter(login), chosen):
                raise HTTPException(422, "Ese perímetro queda fuera de lo que tienes asignado")
            changes["perimeter"] = chosen
    if body.muted_rules is not None:
        if not all(_RULE_ID.match(r) for r in body.muted_rules):
            raise HTTPException(422, "Regla no válida")
        changes["muted_rules"] = list(dict.fromkeys(body.muted_rules))
    if body.email_digest is not None:
        changes["email_digest"] = body.email_digest
    if changes:
        store.set_prefs(login, **changes)
    return _prefs_out(store, login)
