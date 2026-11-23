"""Mi panel endpoints (ADR-0042): a per-user dashboard of pinned definitions, recomputed on every load.

GET    /api/panel              the user's cards (definitions only, no figures), in order
POST   /api/panel              pin a Consulta turn or a lens section (validated; same definition twice = same card)
PATCH  /api/panel/{id}         rename, move and/or resize ({title?, order?, width?: full|half})
DELETE /api/panel/{id}         remove
GET    /api/panel/{id}/render  the card recomputed on the current close (no LLM); `status: stale` + honest reason when it
                               cannot be (never stale figures)

Every call is scoped by `current_user`; someone else's card answers 404.

TRACE: ADR-0042; ADR-0009
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from app.agents.consulta.v4 import pipeline
from app.api.deps import get_state
from app.api.identity import User, current_user
from app.consulta.store import NotFound
from app.panel import service as SV
from app.panel.models import CardOut, CardPatch, CardRender, PinConsulta, PinRequest, PinResult
from app.panel.store import CardNotFound, PanelError, PanelStore, StoredCard

router = APIRouter(prefix="/api/panel")
log = logging.getLogger(__name__)


def _store(request: Request) -> PanelStore:
    return get_state(request).panel


def _out(c: StoredCard) -> CardOut:
    return CardOut(
        id=c.id, kind=c.kind, title=c.title, position=c.position, created_at=c.created_at, owner=c.owner,
        source=c.source, definition=c.definition, width=c.width,
    )  # fmt: skip


def _engine() -> pipeline.V3Engine | None:
    try:
        return pipeline.get_engine()
    except Exception:  # noqa: BLE001  the lens cards still render without the Consulta engine
        log.warning("mi panel: Consulta engine unavailable", exc_info=True)
        return None


def _http(e: PanelError) -> HTTPException:
    return HTTPException(e.status, e.message)


def _not_found() -> HTTPException:
    return HTTPException(404, "Tarjeta no encontrada")


@router.get("", response_model=list[CardOut])
def list_cards(request: Request, user: User = Depends(current_user)) -> list[CardOut]:
    return [_out(c) for c in _store(request).list(user.user)]


@router.post("", response_model=PinResult)
def pin(
    body: PinRequest, request: Request, response: Response, user: User = Depends(current_user)
) -> PinResult:
    state = get_state(request)
    try:
        if isinstance(body, PinConsulta):
            engine = _engine()
            if engine is None:
                raise PanelError(503, "El motor de Consulta no está disponible.")
            try:
                turn = next(
                    t
                    for t in state.conversations.get(body.conversation_id, user.user).turns
                    if t.id == body.turn_id
                )
            except (NotFound, StopIteration) as e:
                raise PanelError(404, "Respuesta no encontrada") from e
            source, definition, default_title, key = SV.consulta_definition(engine, turn, body)
        else:
            source, definition, default_title, key = SV.lens_definition(state, body)
        card, created = _store(request).add(
            user.user,
            body.kind,
            (body.title or "").strip() or default_title,
            source,
            definition,
            dedupe_key=key,
        )
    except PanelError as e:
        raise _http(e) from e
    response.status_code = 201 if created else 200
    return PinResult(card=_out(card), created=created)


@router.patch("/{card_id}", response_model=CardOut)
def patch_card(
    card_id: str, body: CardPatch, request: Request, user: User = Depends(current_user)
) -> CardOut:
    if body.title is None and body.order is None and body.width is None:
        raise HTTPException(422, "Indica el título, la posición o el ancho.")
    try:
        return _out(_store(request).update(user.user, card_id, title=body.title, order=body.order, width=body.width))
    except CardNotFound as e:
        raise _not_found() from e
    except PanelError as e:
        raise _http(e) from e


@router.delete("/{card_id}", status_code=204)
def delete_card(card_id: str, request: Request, user: User = Depends(current_user)) -> Response:
    try:
        _store(request).delete(user.user, card_id)
    except CardNotFound as e:
        raise _not_found() from e
    return Response(status_code=204)


@router.get("/{card_id}/render", response_model=CardRender)
def render_card(card_id: str, request: Request, user: User = Depends(current_user)) -> CardRender:
    try:
        card = _store(request).get(user.user, card_id)
    except CardNotFound as e:
        raise _not_found() from e
    return SV.render_card(get_state(request), _engine() if card.kind == "consulta" else None, card)
