"""Consulta endpoints: identity (/api/me), conversation history and /api/ask (FR-14, ADR-0009).

Every store call is scoped by the user from app.api.identity; foreign conversations answer 404.
Consulta itself is T4: until then the turn is persisted with answer_md=null + error and the API answers 503
(carrying conversation_id/turn_id) so the chat keeps its history. Nothing is invented.

TRACE: REQ FR-14, FR-11 (TDS §7, §8); ADR-0009; ADR-0038 (feedback); ADR-0041 (one version: v4)
"""

from __future__ import annotations

import logging
import re

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse

from app.agents.consulta.session import turn_log_context
from app.api import schemas as S
from app.api.deps import get_state
from app.api.identity import User, current_user
from app.api.ratelimit import ask_limiter, too_many_message
from app.consulta import actions as ACT
from app.consulta import context_used as CU
from app.consulta import next_steps as NS
from app.consulta import runner
from app.consulta.store import Conversation, ConversationStore, NotFound, Turn, make_title
from app.panel.service import pin_formats
from app.users import blocks_of

STATE_CONTEXT_KEY = (
    "_v3_state"  # = v3.pipeline.STATE_CONTEXT_KEY; duplicated so the router does not import v3 eagerly
)

CHOICE_CONTEXT_KEY = "choice"  # = v3.pipeline.CHOICE_KEY

router = APIRouter(prefix="/api")
log = logging.getLogger(__name__)

# L2 / R6: the only keys of the client's `context` that anything reads (`lens`: v2 planner and v3 policy; `block`: v2 follow-ups),
# each a short token. Everything else (choice, conversation_id, _v3_state, free text) is dropped before it is persisted or merged.
CONTEXT_ALLOWED = {"lens": re.compile(r"^[A-Za-z0-9_-]{1,40}$"), "block": re.compile(r"^[\w .-]{1,40}$")}


def clean_context(raw: dict | None) -> dict:
    return {
        k: v
        for k, v in (raw or {}).items()
        if k in CONTEXT_ALLOWED and isinstance(v, str) and CONTEXT_ALLOWED[k].match(v)
    }


def _store(request: Request) -> ConversationStore:
    return get_state(request).conversations


def _summary(c: Conversation) -> S.ConversationSummary:
    return S.ConversationSummary(
        id=c.id,
        title=c.title,
        created_at=c.created_at,
        updated_at=c.updated_at,
        turns=c.turn_count,
        load_id=c.load_id,
        deleted_at=c.deleted_at,
    )


def _turn(t: Turn) -> S.TurnOut:
    v = t.view or {}
    return S.TurnOut(
        outcome=t.outcome,
        understood=v.get("understood"),
        assumptions=v.get("assumptions"),
        clarify_options=v.get("clarify_options"),
        engine="v3" if t.engine == "v3" else None,
        unverified=v.get("unverified"),
        context_used=v.get("context_used"),
        next_steps=v.get("next_steps"),
        alternatives=v.get("alternatives"),
        correction=v.get("correction"),
        pin_formats=pin_formats(t.outcome, t.verified, t.components or t.charts, t.state),
        trace_id=t.trace_id,
        id=t.id,
        seq=t.seq,
        question=t.question,
        answer_md=t.answer_md,
        charts=t.charts,
        components=t.components or t.charts,
        tool_calls=t.tool_calls,
        verified=t.verified,
        error=t.error,
        created_at=t.created_at,
    )


def _detail(c: Conversation) -> S.ConversationDetail:
    return S.ConversationDetail(
        id=c.id,
        title=c.title,
        created_at=c.created_at,
        updated_at=c.updated_at,
        load_id=c.load_id,
        context=c.context,
        turns=[_turn(t) for t in c.turns],
    )


def _not_found() -> HTTPException:
    return HTTPException(404, "Conversación no encontrada")


@router.get("/me", response_model=S.MeResponse)
def me(user: User = Depends(current_user)) -> S.MeResponse:
    from app.users import blocks_of, get_user  # noqa: PLC0415  (ADR-0036)

    rec = get_user(user.user)
    return S.MeResponse(
        user=user.user, source=user.source, role=user.role,
        display_name=(rec.display_name if rec and rec.display_name != rec.login else None)
        or user.display
        or (rec.display_name if rec else None),
        blocks=blocks_of(user.user),
    )  # fmt: skip


@router.get("/conversations", response_model=list[S.ConversationSummary])
def list_conversations(request: Request, user: User = Depends(current_user)) -> list[S.ConversationSummary]:
    return [_summary(c) for c in _store(request).list(user.user)]


@router.get("/conversations/trash", response_model=list[S.ConversationSummary])
def list_trash(request: Request, user: User = Depends(current_user)) -> list[S.ConversationSummary]:
    """Papelera: this user's soft-deleted conversations (declared before /{conv_id})."""
    return [_summary(c) for c in _store(request).list_trash(user.user)]


@router.get("/conversations/{conv_id}", response_model=S.ConversationDetail)
def get_conversation(
    conv_id: str, request: Request, user: User = Depends(current_user)
) -> S.ConversationDetail:
    try:
        return _detail(_store(request).get(conv_id, user.user))
    except NotFound as e:
        raise _not_found() from e


@router.patch("/conversations/{conv_id}", response_model=S.ConversationSummary)
def rename_conversation(
    conv_id: str, body: S.ConversationRename, request: Request, user: User = Depends(current_user)
) -> S.ConversationSummary:
    try:
        return _summary(_store(request).rename(conv_id, user.user, body.title))
    except NotFound as e:
        raise _not_found() from e


@router.post("/conversations/{conv_id}/restore", response_model=S.ConversationSummary)
def restore_conversation(
    conv_id: str, request: Request, user: User = Depends(current_user)
) -> S.ConversationSummary:
    try:
        return _summary(_store(request).restore(conv_id, user.user))
    except NotFound as e:
        raise _not_found() from e


@router.delete("/conversations/{conv_id}", status_code=204)
def delete_conversation(
    conv_id: str, request: Request, purge: bool = False, user: User = Depends(current_user)
) -> Response:
    """Default: SOFT delete (to the trash). ?purge=true: hard delete, only for one already in the trash."""
    store = _store(request)
    try:
        if purge:
            store.purge(conv_id, user.user)
        else:
            store.delete(conv_id, user.user)
    except NotFound as e:
        raise _not_found() from e
    return Response(status_code=204)


def _plan_of(tool_calls: list[dict] | None) -> dict | None:
    """The Consulta v2 plan of a turn (rides on the planner entry): follow-ups start from it."""
    for c in tool_calls or []:
        plan = (c.get("args") or {}).get("plan") if c.get("tool") == "v2.planner" else None
        if isinstance(plan, dict):
            return plan
    return None


def _follow_up_data(res: runner.ConsultaResult, question: str, cu: dict | None) -> dict:
    """S6 chips, S7 alternatives and S8 correction of a turn: optional keys, only the ones that apply (never raises)."""
    out: dict = {}
    try:
        ok = res.outcome in ("verified", "verified_with_assumption")  # v4 = v3 core: the verdict decides
        has_chart = bool(res.charts) or any(c.get("type") == "chart" for c in res.components or [])
        query, _ = CU._v3_focus_query(res.state_json, only_new=True)  # noqa: SLF001
        items = CU.v3_items(query) if query is not None else []
        chips = NS.v3_chips(query, has_chart=has_chart) if ok else []
        alts = ACT.v3_alternatives(res.assumptions, items) if ok else []
        if chips:
            out["next_steps"] = chips
        if alts:
            out["alternatives"] = alts
        corr = ACT.correction(question, cu) if ok else None
        if corr:
            out["correction"] = corr
    except Exception:  # noqa: BLE001  (a display aid never breaks the answer, but it is never silent)
        log.warning("consulta: follow-up data not built", exc_info=True)
    return out


@router.post(
    "/conversations/{conv_id}/turns/{turn_id}/feedback",
    response_model=S.FeedbackResponse,
    response_model_exclude_none=True,
)
def turn_feedback(
    conv_id: str,
    turn_id: str,
    body: S.FeedbackRequest,
    request: Request,
    user: User = Depends(current_user),
) -> S.FeedbackResponse:
    """👍/👎 (+ reason + comment) on one turn, linked to the turn's trace id (design 18 §11.3). One per user and turn."""
    try:
        row = _store(request).add_feedback(
            conv_id, turn_id, user.user, body.rating, body.reason, (body.comment or "").strip() or None
        )
    except NotFound as e:
        raise _not_found() from e
    return S.FeedbackResponse(**row)


@router.post(
    "/ask",
    response_model=S.AskResponse,
    response_model_exclude_none=True,  # v3-only fields vanish for v1/v2 answers: their payload is byte-identical to before
    responses={503: {"description": "Consulta unavailable (T4)"}},
)
def ask(body: S.AskRequest, request: Request, user: User = Depends(current_user)):
    limited = ask_limiter.check(user.user)
    if limited:
        retry, window = limited
        log.warning("ask rate limit hit by %s (%s window)", user.user, window)
        return JSONResponse(
            {"detail": too_many_message(window, retry)},
            status_code=429,
            headers={"Retry-After": str(max(1, int(retry) + 1))},
        )
    state = get_state(request)
    store = state.conversations
    context = clean_context(
        body.context
    )  # whitelisted + size-capped; `choice` only ever comes from body.choice
    try:
        if body.conversation_id:
            conv = store.get(body.conversation_id, user.user)  # 404 when missing or someone else's
        else:
            load_id = state.repo.current_load_id() if state.has_load() else None
            conv = store.create(user.user, make_title(body.question), load_id, context)
    except NotFound as e:
        raise _not_found() from e

    reset, drop = CU.parse_directives(
        body.context
    )  # per-turn instructions: never persisted, never in the v2 prompt
    # «quitar» / «empezar de cero» REPLACE the latest turn: its question is re-run from the state BEFORE it (a list
    # operation such as «suma?» must not run on top of the answer the turn itself already produced).
    redo = (reset or bool(drop)) and CU.parse_redo(body.context) and bool(conv.turns)
    replaced = conv.turns[-1] if redo else None
    prior = list(conv.turns[:-1] if redo else conv.turns)  # the live turns this one builds on
    prev_question = prior[-1].question if prior else None
    turn = store.append_turn(conv.id, user.user, body.question)
    history = [(t.question, t.answer_md, _plan_of(t.tool_calls)) for t in prior]
    ctx = {**clean_context(conv.context), **context}
    if body.choice:
        ctx[CHOICE_CONTEXT_KEY] = (
            body.choice
        )  # a clicked clarification option: the stored plan, no LLM (§12.3)
    # v4 = ONE merged engine on the v3 core (runner.run_v4, ADR-0041 amended): always the v3 state path. Old turns
    # answered by v2 carry no state: a follow-up to one starts from the latest stored v3 state, else fresh.
    dropped_items: list[dict] = []
    # server-side identity, never the client's
    ctx["conversation_id"] = conv.id
    ctx["_user"] = user.user  # T1 admission counts distinct users (L3)
    ctx["_user_blocks"] = blocks_of(user.user)  # «mi bloque» / «mis clientes» (ISSUE-065): server-side, never the client's
    prev_state = store.last_v3_state(
        conv.id, user.user, before_seq=replaced.seq if replaced else None
    )  # None = new conversation (design §6.5)
    state = prev_state
    if reset:
        state = CU.v3_reset_state(prev_state)
    elif drop:
        state, dropped_items = CU.v3_apply_drop(prev_state, drop)
    ctx[STATE_CONTEXT_KEY] = state
    try:
        with turn_log_context(conv.id, turn.seq, prev_question, keep_text=not runner.redact_logs()):
            res = runner.run_consulta(body.question, ctx, history)
    except runner.ConsultaUnavailable as e:
        log.warning("consulta unavailable for turn %s: %s", turn.id, e, exc_info=True)
        store.fail_turn(turn.id, user.user, str(e))
        return JSONResponse(
            {"detail": str(e), "conversation_id": conv.id, "turn_id": turn.id}, status_code=503
        )
    cu = CU.v3_context_used(
        prev_state, res.state_json, res.plan_json, body.question,
        dropped_by_user=dropped_items, reset=reset, note=None,
    )  # fmt: skip
    extras = _follow_up_data(res, body.question, cu)
    runner.write_turn_link(
        res, conversation_id=conv.id, turn_seq=turn.seq, question=body.question, prev_question=prev_question,
        engine=f"v4:{res.engine}", reset=reset,
        dropped=len(dropped_items),
    )  # fmt: skip
    if replaced is not None:
        store.supersede_turn(
            replaced.id, user.user
        )  # only now: a failed re-run (503) leaves the old answer live
    filled = store.fill_turn(
        turn.id, user.user, res.answer_md, res.charts, res.tool_calls, res.verified, res.components,
        engine=res.engine, plan=res.plan_json, state=res.state_json, outcome=res.outcome,
        trace_id=res.trace_id, plan_hash=res.plan_hash,
        view=(
            {"understood": res.understood, "assumptions": res.assumptions, "clarify_options": res.clarify_options}
            | ({"context_used": cu} if cu else {})
            | extras
            if res.engine == "v3"
            else (
                ({"unverified": res.unverified} if res.unverified else {}) | ({"context_used": cu} if cu else {})
                | extras
                or None
            )
        ),
    )  # fmt: skip
    v3 = res.engine == "v3"
    return S.AskResponse(
        conversation_id=conv.id,
        turn_id=filled.id,
        answer_md=res.answer_md,
        charts=res.charts,
        components=res.components,
        tool_calls=res.tool_calls,
        verified=res.verified,
        engine="v3" if v3 else None,
        plan_hash=res.plan_hash if v3 else None,
        outcome=res.outcome,  # v3 verdict; v1/v2 only when not verified: "clarify" | "unverified"
        understood=res.understood if v3 else None,
        assumptions=res.assumptions if v3 else None,
        clarify_options=res.clarify_options if v3 else None,
        trace_id=res.trace_id if v3 else None,
        unverified=res.unverified,
        context_used=cu,
        next_steps=extras.get("next_steps"),
        alternatives=extras.get("alternatives"),
        correction=extras.get("correction"),
        pin_formats=pin_formats(res.outcome, res.verified, res.components, res.state_json) if v3 else None,
    )
