"""Chat sessions + messages (+ SSE agent)."""

from __future__ import annotations

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import ValidationError
from sqlalchemy.orm import Session

from agent.llm_providers import (
    MissingModelCredentialError,
    UnknownModelError,
    is_known_model,
    resolve_model,
)
from agent.reasoning import Reasoning
from agent.turn_context import TurnContext
from app.api.deps import get_current_user
from app.api.errors import raise_service_error
from app.api.sse import stream_run_sse
from app.db.models import ChatSession, User
from app.db.session import get_db
from app.schemas.chat import (
    AskFromSelectionRequest,
    ChatMessageCreate,
    ChatSessionCreate,
    ChatSessionListOut,
    ChatSessionOut,
    ChatSessionUpdate,
    ForkRequest,
    MessageEditRequest,
    MessageOut,
    MessageRegenerateRequest,
    SessionSearchHitOut,
    SessionSearchOut,
)
from app.schemas.chat_context import ContextAck, ContextPreferences
from app.services import chat_context as context_svc
from app.services import chat_runs
from app.services import chat_sessions as chat_svc
from app.services import messages as messages_svc
from app.services.chat_sessions import (
    DEFAULT_SESSION_PAGE_LIMIT,
    MAX_SESSION_PAGE_LIMIT,
    MIN_SEARCH_QUERY_LEN,
)
from app.services.errors import ServiceError

router = APIRouter(prefix="/chat", tags=["chat"])


def _resolve_request_model(
    model: str | None,
    reasoning: Reasoning | None,
    *,
    saved_reasoning: Reasoning | None = None,
) -> tuple[str, Reasoning | None]:
    """Kiểm tra model và cấu hình suy luận trước khi ghi dữ liệu."""
    try:
        resolved = resolve_model(model)
    except UnknownModelError:
        raise HTTPException(
            status_code=400, detail=f"Unknown model: {(model or '').strip()}"
        ) from None
    except MissingModelCredentialError:
        # Trả dữ liệu công khai, không đưa tên biến môi trường hoặc secret ra client.
        raise HTTPException(
            status_code=503,
            detail={
                "code": "model_unavailable",
                "message": "Model chưa được cấu hình để sử dụng.",
            },
        ) from None
    options = resolved.reasoning
    if reasoning is not None and not options.accepts(reasoning):
        raise HTTPException(
            status_code=400,
            detail={
                "code": "unsupported_reasoning",
                "message": "Model không hỗ trợ cấu hình suy luận đã chọn.",
            },
        )
    if (
        reasoning is None
        and saved_reasoning is not None
        and options.accepts(saved_reasoning)
    ):
        reasoning = saved_reasoning
    return resolved.catalog_id, reasoning or options.default_reasoning


def _model_from_message_metadata(msg) -> str | None:
    meta = getattr(msg, "metadata_", None) or {}
    if not isinstance(meta, dict):
        return None
    raw = meta.get("model")
    if isinstance(raw, str) and raw.strip() and is_known_model(raw.strip()):
        return raw.strip()
    return None


def _reasoning_from_message_metadata(msg) -> Reasoning | None:
    meta = msg.metadata_
    if not isinstance(meta, dict) or "reasoning" not in meta:
        return None
    try:
        return Reasoning.model_validate(meta["reasoning"])
    except ValidationError:
        return None


def _model_metadata(model: str, reasoning: Reasoning | None) -> dict:
    metadata: dict = {"model": model}
    if reasoning is not None:
        metadata["reasoning"] = reasoning.model_dump()
    return metadata


_SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
}


def _message_out(msg) -> MessageOut:
    return MessageOut(
        id=msg.id,
        session_id=msg.session_id,
        parent_message_id=msg.parent_message_id,
        role=msg.role,
        content=msg.content,
        metadata=msg.metadata_,
        created_at=msg.created_at,
    )


def _session_out(
    db: Session,
    row: ChatSession,
    *,
    has_unread: bool | None = None,
) -> ChatSessionOut:
    unread = (
        has_unread if has_unread is not None else chat_svc.session_has_unread(db, row)
    )
    return ChatSessionOut(
        id=row.id,
        project_id=row.project_id,
        title=row.title,
        is_main=row.is_main,
        is_pinned=row.is_pinned,
        pinned_at=row.pinned_at,
        run_status=row.run_status,  # type: ignore[arg-type]
        active_run_id=row.active_run_id,
        last_used=row.last_used,
        last_read_at=row.last_read_at,
        last_message_at=row.last_message_at,
        has_unread=unread,
        parent_session_id=row.parent_session_id,
        forked_from_message_id=row.forked_from_message_id,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _sessions_out(db: Session, rows: list[ChatSession]) -> list[ChatSessionOut]:
    # Only running rows can be stale — skip heal work for idle/completed.
    healed: list[ChatSession] = []
    for row in rows:
        if row.run_status == "running":
            healed.append(chat_runs.heal_stale_run_state(db, row))
        else:
            healed.append(row)
    unread_map = chat_svc.map_has_unread(healed)
    return [
        _session_out(db, row, has_unread=unread_map.get(row.id, False))
        for row in healed
    ]


async def _start_and_stream(
    *,
    db: Session,
    session: ChatSession,
    user_msg,
    model: str,
    reasoning: Reasoning | None = None,
    context_ack: ContextAck | None = None,
    turn_context: TurnContext | None = None,
    browser_context_id: str | None = None,
) -> StreamingResponse:
    try:
        run_id = await chat_runs.start_chat_run(
            db,
            session=session,
            user_message_id=user_msg.id,
            model=model,
            reasoning=reasoning,
            context_ack=context_ack,
            turn_context=turn_context,
            browser_context_id=browser_context_id,
        )
    except ServiceError as exc:
        raise_service_error(exc)
    return StreamingResponse(
        stream_run_sse(run_id),
        media_type="text/event-stream",
        headers=_SSE_HEADERS,
    )


@router.get("/sessions", response_model=ChatSessionListOut)
def list_sessions(
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    project_id: uuid.UUID | None = None,
    limit: Annotated[
        int,
        Query(
            ge=1,
            le=MAX_SESSION_PAGE_LIMIT,
            description="Số session mỗi trang",
        ),
    ] = DEFAULT_SESSION_PAGE_LIMIT,
    offset: Annotated[
        int,
        Query(ge=0, description="Bỏ qua N session đầu (sau sort)"),
    ] = 0,
) -> ChatSessionListOut:
    rows, has_more = chat_svc.list_main_sessions_page(
        db,
        user.id,
        project_id=project_id,
        limit=limit,
        offset=offset,
    )
    # Estimate only — avoid COUNT(*) on every page fetch.
    total = offset + len(rows) + (1 if has_more else 0)
    return ChatSessionListOut(
        items=_sessions_out(db, rows),
        total=total,
        limit=limit,
        offset=offset,
        has_more=has_more,
    )


@router.get("/sessions/search", response_model=SessionSearchOut)
def search_sessions(
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    q: Annotated[
        str,
        Query(
            min_length=MIN_SEARCH_QUERY_LEN,
            description="Chuỗi tìm (title và/hoặc nội dung message)",
        ),
    ],
    scope: Annotated[
        Literal["all", "title", "messages"],
        Query(description="all | title | messages"),
    ] = "all",
    project_id: uuid.UUID | None = None,
    limit: Annotated[
        int,
        Query(ge=1, le=MAX_SESSION_PAGE_LIMIT),
    ] = DEFAULT_SESSION_PAGE_LIMIT,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> SessionSearchOut:
    try:
        hits, has_more = chat_svc.search_sessions(
            db,
            user.id,
            q=q,
            scope=scope,
            project_id=project_id,
            limit=limit,
            offset=offset,
        )
    except ServiceError as exc:
        raise_service_error(exc)

    sessions = [h.session for h in hits]
    # Heal running + unread như list sessions.
    out_sessions = {
        s.id: so for s, so in zip(sessions, _sessions_out(db, sessions), strict=True)
    }
    items = [
        SessionSearchHitOut(
            session=out_sessions[h.session.id],
            match_in=h.match_in,
            snippet=h.snippet,
            message_id=h.message_id,
        )
        for h in hits
    ]
    total = offset + len(items) + (1 if has_more else 0)
    return SessionSearchOut(
        items=items,
        total=total,
        limit=limit,
        offset=offset,
        has_more=has_more,
        q=q.strip(),
        scope=scope,
    )


@router.get("/context-preferences", response_model=ContextPreferences)
def get_context_preferences(
    user: Annotated[User, Depends(get_current_user)],
) -> ContextPreferences:
    return ContextPreferences(location_enabled=user.location_enabled)


@router.patch("/context-preferences", response_model=ContextPreferences)
def patch_context_preferences(
    body: ContextPreferences,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ContextPreferences:
    account = context_svc.lock_account(db, user.id)
    context_svc.set_location_preference(db, account, body.location_enabled)
    db.commit()
    return body


@router.post("/sessions", response_model=ChatSessionOut, status_code=201)
def create_session(
    body: ChatSessionCreate,
    request: Request,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ChatSessionOut:
    try:
        row = context_svc.replayed_creation(db, user, body)
        if row is None:
            row = chat_svc.create_main_session(
                db, user.id, title=body.title, project_id=body.project_id
            )
        ack, _ = context_svc.prepare_context(
            db, user, row, body, request, creating=True
        )
        db.commit()
        db.refresh(row)
    except ServiceError as exc:
        raise_service_error(exc)
    result = _session_out(db, row)
    result.context_ack = ack
    return result


@router.get("/sessions/{session_id}", response_model=ChatSessionOut)
def get_session(
    session_id: uuid.UUID,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ChatSessionOut:
    try:
        row = chat_svc.get_owned_session(db, user.id, session_id)
        row = chat_runs.heal_stale_run_state(db, row)
    except ServiceError as exc:
        raise_service_error(exc)
    return _session_out(db, row)


@router.post("/sessions/{session_id}/read", response_model=ChatSessionOut)
def mark_session_read(
    session_id: uuid.UUID,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ChatSessionOut:
    try:
        row = chat_svc.mark_session_read(db, user.id, session_id)
        db.commit()
        db.refresh(row)
    except ServiceError as exc:
        raise_service_error(exc)
    return _session_out(db, row, has_unread=False)


@router.patch("/sessions/{session_id}", response_model=ChatSessionOut)
def patch_session(
    session_id: uuid.UUID,
    body: ChatSessionUpdate,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ChatSessionOut:
    try:
        row = chat_svc.update_session_title(db, user.id, session_id, title=body.title)
        db.commit()
        db.refresh(row)
    except ServiceError as exc:
        raise_service_error(exc)
    return _session_out(db, row)


@router.post("/sessions/{session_id}/pin", response_model=ChatSessionOut)
def pin_session(
    session_id: uuid.UUID,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ChatSessionOut:
    try:
        row = chat_svc.pin_session(db, user.id, session_id)
        db.commit()
        db.refresh(row)
    except ServiceError as exc:
        raise_service_error(exc)
    return _session_out(db, row)


@router.delete("/sessions/{session_id}/pin", response_model=ChatSessionOut)
def unpin_session(
    session_id: uuid.UUID,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ChatSessionOut:
    try:
        row = chat_svc.unpin_session(db, user.id, session_id)
        db.commit()
        db.refresh(row)
    except ServiceError as exc:
        raise_service_error(exc)
    return _session_out(db, row)


@router.delete("/sessions/{session_id}", status_code=204, response_class=Response)
def delete_session(
    session_id: uuid.UUID,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    try:
        chat_svc.delete_session(db, user.id, session_id)
        db.commit()
    except ServiceError as exc:
        raise_service_error(exc)
    return Response(status_code=204)


@router.get(
    "/sessions/{session_id}/subsessions",
    response_model=list[ChatSessionOut],
)
def list_subsessions(
    session_id: uuid.UUID,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> list[ChatSessionOut]:
    try:
        rows = chat_svc.list_subsessions(db, user.id, session_id)
    except ServiceError as exc:
        raise_service_error(exc)
    return _sessions_out(db, rows)


@router.post(
    "/sessions/{session_id}/fork",
    response_model=ChatSessionOut,
    status_code=201,
)
def fork_session(
    session_id: uuid.UUID,
    body: ForkRequest,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ChatSessionOut:
    try:
        row = chat_svc.fork_subsession(
            db,
            user.id,
            session_id,
            forked_from_message_id=body.forked_from_message_id,
        )
        db.commit()
        db.refresh(row)
    except ServiceError as exc:
        raise_service_error(exc)
    return _session_out(db, row)


@router.get(
    "/sessions/{session_id}/messages",
    response_model=list[MessageOut],
)
def list_messages(
    session_id: uuid.UUID,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> list[MessageOut]:
    try:
        session = chat_svc.get_owned_session(db, user.id, session_id)
        rows = chat_svc.list_session_messages(db, session)
    except ServiceError as exc:
        raise_service_error(exc)
    return [_message_out(m) for m in rows]


@router.get(
    "/sessions/{session_id}/context",
    response_model=list[MessageOut],
)
def get_context(
    session_id: uuid.UUID,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> list[MessageOut]:
    try:
        session = chat_svc.get_owned_session(db, user.id, session_id)
        rows = chat_svc.assemble_context_messages(db, session)
    except ServiceError as exc:
        raise_service_error(exc)
    return [_message_out(m) for m in rows]


@router.get("/sessions/{session_id}/runs/{run_id}/stream")
async def stream_existing_run(
    session_id: uuid.UUID,
    run_id: uuid.UUID,
    request: Request,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> StreamingResponse:
    """Reconnect SSE tới run đang chạy / vừa xong (replay + live)."""
    try:
        session = chat_svc.get_owned_session(db, user.id, session_id)
    except ServiceError as exc:
        raise_service_error(exc)

    run = chat_runs.get_run(db, run_id)
    if run is None or run.session_id != session.id or run.user_id != user.id:
        raise HTTPException(status_code=404, detail="Run not found")

    raw_sequence = request.headers.get("last-event-id", "0")
    if (
        not raw_sequence.isascii()
        or not raw_sequence.isdecimal()
        or len(raw_sequence) > 10
    ):
        raise HTTPException(status_code=400, detail="Invalid Last-Event-ID")
    after = int(raw_sequence)
    if after > run.last_sequence:
        raise HTTPException(status_code=400, detail="Invalid Last-Event-ID")

    # Release the request connection before waiting for SSE events.
    db.rollback()
    return StreamingResponse(
        stream_run_sse(run_id, after),
        media_type="text/event-stream",
        headers=_SSE_HEADERS,
    )


@router.post("/sessions/{session_id}/messages")
async def post_message(
    session_id: uuid.UUID,
    body: ChatMessageCreate,
    request: Request,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> StreamingResponse:
    catalog_model, reasoning = _resolve_request_model(body.model, body.reasoning)
    try:
        context_svc.lock_account(db, user.id)
        session = chat_runs.lock_chat_session(db, user.id, session_id)
        chat_runs.ensure_session_idle(db, session)
        latest = messages_svc.latest_message(db, session)
        user_msg = messages_svc.add_message(
            db,
            session,
            role="user",
            content=body.content.strip(),
            metadata=_model_metadata(catalog_model, reasoning),
            parent_message_id=latest.id if latest is not None else None,
        )
        chat_svc.mark_session_read(db, user.id, session.id)
        ack, turn = context_svc.prepare_context(
            db, user, session, body, request, message=user_msg
        )
    except ServiceError as exc:
        raise_service_error(exc)

    return await _start_and_stream(
        db=db,
        session=session,
        user_msg=user_msg,
        model=catalog_model,
        reasoning=reasoning,
        context_ack=ack,
        turn_context=turn,
        browser_context_id=body.browser_context_id,
    )


@router.post("/sessions/{session_id}/regenerate")
async def regenerate_message(
    session_id: uuid.UUID,
    body: MessageRegenerateRequest,
    request: Request,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> StreamingResponse:
    """Re-run from an existing user message — no duplicate user row."""
    try:
        context_svc.lock_account(db, user.id)
        chat_runs.lock_chat_session(db, user.id, session_id)
        target_session, user_msg = messages_svc.prepare_regenerate_target(
            db,
            user.id,
            session_id,
            user_message_id=body.user_message_id,
        )
        original_model = _model_from_message_metadata(user_msg)
        requested_model = (body.model or "").strip() or original_model
        saved_reasoning = (
            _reasoning_from_message_metadata(user_msg)
            if original_model is not None
            and requested_model == original_model
            and "reasoning" not in body.model_fields_set
            else None
        )
        catalog_model, reasoning = _resolve_request_model(
            requested_model, body.reasoning, saved_reasoning=saved_reasoning
        )
        chat_runs.ensure_session_idle(db, target_session)
        chat_svc.mark_session_read(db, user.id, target_session.id)
        ack, turn = context_svc.prepare_context(
            db, user, target_session, body, request, message=user_msg, regenerate=True
        )
    except ServiceError as exc:
        raise_service_error(exc)

    return await _start_and_stream(
        db=db,
        session=target_session,
        user_msg=user_msg,
        model=catalog_model,
        reasoning=reasoning,
        context_ack=ack,
        turn_context=turn,
        browser_context_id=body.browser_context_id,
    )


@router.post("/sessions/{session_id}/messages/{message_id}/edit")
async def edit_message(
    session_id: uuid.UUID,
    message_id: uuid.UUID,
    body: MessageEditRequest,
    request: Request,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> StreamingResponse:
    catalog_model, reasoning = _resolve_request_model(body.model, body.reasoning)
    try:
        context_svc.lock_account(db, user.id)
        chat_runs.lock_chat_session(db, user.id, session_id)
        target_session, user_msg = messages_svc.prepare_edit_target(
            db,
            user.id,
            session_id,
            message_id,
            new_content=body.content.strip(),
        )
        chat_runs.ensure_session_idle(db, target_session)
        # Ghi model đã chọn lên user message mới (edit tạo sibling).
        meta = dict(user_msg.metadata_ or {})
        meta.pop("reasoning", None)
        meta.update(_model_metadata(catalog_model, reasoning))
        user_msg.metadata_ = meta
        db.add(user_msg)
        chat_svc.mark_session_read(db, user.id, target_session.id)
        ack, turn = context_svc.prepare_context(
            db, user, target_session, body, request, message=user_msg, edited=True
        )
    except ServiceError as exc:
        raise_service_error(exc)

    return await _start_and_stream(
        db=db,
        session=target_session,
        user_msg=user_msg,
        model=catalog_model,
        reasoning=reasoning,
        context_ack=ack,
        turn_context=turn,
        browser_context_id=body.browser_context_id,
    )


@router.post("/sessions/{session_id}/ask-from-selection")
async def ask_from_selection(
    session_id: uuid.UUID,
    body: AskFromSelectionRequest,
    request: Request,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> StreamingResponse:
    catalog_model, reasoning = _resolve_request_model(body.model, body.reasoning)
    try:
        context_svc.lock_account(db, user.id)
        session = chat_runs.lock_chat_session(db, user.id, session_id)
        if body.target == "main":
            destination = (
                chat_svc.get_owned_session(db, user.id, session.parent_session_id)
                if session.parent_session_id is not None
                else session
            )
            chat_runs.ensure_session_idle(db, destination)
        elif not session.is_main:
            chat_runs.ensure_session_idle(db, session)
        target_session, user_msg = messages_svc.prepare_ask_from_selection(
            db,
            user.id,
            session_id,
            message_id=body.message_id,
            selected_text=body.selected_text,
            target=body.target,
            question=body.question,
        )
        chat_runs.ensure_session_idle(db, target_session)
        meta = dict(user_msg.metadata_ or {})
        meta.update(_model_metadata(catalog_model, reasoning))
        user_msg.metadata_ = meta
        db.add(user_msg)
        chat_svc.mark_session_read(db, user.id, target_session.id)
        ack, turn = context_svc.prepare_context(
            db, user, target_session, body, request, message=user_msg
        )
    except ServiceError as exc:
        raise_service_error(exc)

    return await _start_and_stream(
        db=db,
        session=target_session,
        user_msg=user_msg,
        model=catalog_model,
        reasoning=reasoning,
        context_ack=ack,
        turn_context=turn,
        browser_context_id=body.browser_context_id,
    )
