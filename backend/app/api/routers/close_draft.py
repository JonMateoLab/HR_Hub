"""GET /api/close-draft (+ .md / .eml downloads): the deterministic close commentary draft (ADR-0032).

Admin or controller only (viewers 403). Local only: nothing is sent; the .eml is an unsent draft.

TRACE: REQ FR-15; ADR-0027 (roles), ADR-0032
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response

from app.api import schemas as S
from app.api.deps import current_load, get_state
from app.api.identity import User, current_user
from app.close_draft import build_draft, render_eml, render_md
from app.close_draft.models import CloseDraft
from app.close_draft.polish import polish

router = APIRouter(prefix="/api")
NOT_ALLOWED = "El borrador de cierre es solo para administradores y controller"
ALLOWED_ROLES = {"admin", "controller"}


def close_role(user: User = Depends(current_user)) -> User:
    if str(user.role) not in ALLOWED_ROLES:
        raise HTTPException(403, NOT_ALLOWED)
    return user


def _draft(request: Request, prose: bool) -> CloseDraft:
    current_load(request)  # 404 when nothing is loaded
    draft = build_draft(get_state(request))
    return polish(draft) if prose else draft


@router.get("/close-draft", response_model=S.CloseDraftResponse)
def close_draft(
    request: Request,
    prose: bool = Query(
        False, description="Redactar en prosa (beta): LLM verificado; por defecto texto determinista"
    ),
    _: User = Depends(close_role),
) -> CloseDraft:
    return _draft(request, prose)


@router.get("/close-draft.md")
def close_draft_md(request: Request, prose: bool = False, _: User = Depends(close_role)) -> Response:
    return Response(
        render_md(_draft(request, prose)),
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="borrador-cierre.md"'},
    )


@router.get("/close-draft.eml")
def close_draft_eml(request: Request, prose: bool = False, _: User = Depends(close_role)) -> Response:
    return Response(
        render_eml(_draft(request, prose)),
        media_type="message/rfc822",
        headers={"Content-Disposition": 'attachment; filename="borrador-cierre.eml"'},
    )
