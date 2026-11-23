"""User & block management API (ADR-0036). Admin-only: a viewer gets 403 on every endpoint (as /api/config).

The actor of every change is the identity of /api/me, never the body. Business refusals come back in Spanish.

TRACE: REQ FR-09; ADR-0036; ADR-0027
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request

from app.api import parallel_accounts as PA
from app.api import schemas as S
from app.api.deps import get_state
from app.api.identity import User, require_admin
from app.api.state import NoLoadError
from app.users import (
    Perimeter,
    UserError,
    UserRecord,
    UserStore,
    get_store,
    owner_label,
    valid_blocks,
)

router = APIRouter(prefix="/api", dependencies=[Depends(require_admin)])

BLOCK_NOTE = "Los nombres reales de cada bloque los confirma negocio (D6)."


def _store() -> UserStore:
    return get_store()


def _out(u: UserRecord) -> S.UserOut:
    return S.UserOut(
        **{**u.model_dump(), "perimeters": [S.PerimeterBody(**p.model_dump()) for p in u.perimeters]}
    )


def _http(e: UserError) -> HTTPException:
    detail: object = (
        {"errors": [{"field": f, "message": m} for f, m in e.issues], "message": e.message}
        if e.issues
        else e.message
    )
    return HTTPException(e.status, detail)


def _per(items: list[S.PerimeterBody]) -> list[Perimeter]:
    return [Perimeter(**p.model_dump()) for p in items]


@router.get("/users", response_model=list[S.UserOut])
def list_users() -> list[S.UserOut]:
    return [_out(u) for u in _store().list()]


@router.post("/users", response_model=S.UserOut, status_code=201)
def create_user(body: S.UserCreate, admin: User = Depends(require_admin)) -> S.UserOut:
    try:
        return _out(
            _store().create(
                body.login,
                body.display_name,
                body.email,
                body.role,
                body.blocks,
                _per(body.perimeters),
                admin.user,
                body.reason,
            )
        )
    except UserError as e:
        raise _http(e) from e


@router.put("/users/{login}", response_model=S.UserOut)
def update_user(login: str, body: S.UserUpdate, admin: User = Depends(require_admin)) -> S.UserOut:
    sent = body.model_fields_set
    try:
        return _out(
            _store().update(
                login, admin.user, body.reason, display_name=body.display_name, email=body.email, set_email="email" in sent,
                role=body.role, blocks=body.blocks, perimeters=_per(body.perimeters) if body.perimeters is not None else None,
            )
        )  # fmt: skip
    except UserError as e:
        raise _http(e) from e


@router.post("/users/{login}/deactivate", response_model=S.UserOut)
def deactivate_user(
    login: str, body: S.ActiveBody | None = None, admin: User = Depends(require_admin)
) -> S.UserOut:
    try:
        return _out(_store().set_active(login, False, admin.user, body.reason if body else None))
    except UserError as e:
        raise _http(e) from e


@router.post("/users/{login}/activate", response_model=S.UserOut)
def activate_user(
    login: str, body: S.ActiveBody | None = None, admin: User = Depends(require_admin)
) -> S.UserOut:
    try:
        return _out(_store().set_active(login, True, admin.user, body.reason if body else None))
    except UserError as e:
        raise _http(e) from e


@router.get("/users/{login}/history", response_model=list[S.HistoryOut])
def user_history(login: str) -> list[S.HistoryOut]:
    if _store().get(login) is None:
        raise HTTPException(404, "Usuario no encontrado")
    return [S.HistoryOut(**h.model_dump()) for h in _store().history(login)]


@router.get("/blocks", response_model=S.BlocksResponse)
def blocks(request: Request) -> S.BlocksResponse:
    """One row per Responsable block with its active managers (blocks with nobody assigned are in `unassigned`) and one
    per cuenta paralela derived from the data (Sub-Ind outside the portfolios, K-078)."""
    users = [u for u in _store().list() if u.active]
    rows = []
    for b in valid_blocks():
        owners = sorted((u for u in users if b in u.blocks), key=lambda u: u.display_name.casefold())
        rows.append(
            S.BlockOut(
                block=b, managers=[S.Manager(login=u.login, display_name=u.display_name) for u in owners],
                has_manager=bool(owners), label=owner_label(b),
            )
        )  # fmt: skip
    try:
        d = get_state(request).current()
    except NoLoadError:
        d = None  # no load yet: no data to derive the cuentas paralelas from
    return S.BlocksResponse(
        blocks=rows, parallel=PA.rows(d, users), unassigned=[r.block for r in rows if not r.has_manager],
        note=BLOCK_NOTE,
    )  # fmt: skip
