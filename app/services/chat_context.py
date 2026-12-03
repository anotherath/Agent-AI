"""Chốt ngữ cảnh trong giao dịch ghi tin nhắn, trước khi mở SSE."""

from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi import Request
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from agent.turn_context import TurnContext
from app.db.models import (
    ChatBrowserContext,
    ChatContextReceipt,
    ChatSession,
    Message,
    User,
)
from app.schemas.chat_context import (
    BrowserLocation,
    ContextAck,
    ContextRequest,
    NormalizedLocation,
)
from app.services.context_location import browser_city, ip_city

_BROWSER_LOCATION_TTL = timedelta(minutes=15)


def lock_account(db: Session, user_id: UUID) -> User:
    return db.scalars(
        select(User)
        .where(User.id == user_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).one()


def set_location_preference(db: Session, user: User, enabled: bool) -> None:
    user.location_enabled = enabled
    if not enabled:
        db.execute(
            update(ChatBrowserContext)
            .where(
                ChatBrowserContext.session_id.in_(
                    select(ChatSession.id).where(ChatSession.user_id == user.id)
                )
            )
            .values(location=None, location_at=None)
        )


def context_snapshot(message: Message, *, location_enabled: bool) -> TurnContext:
    if message.context_snapshot is None:
        return TurnContext(message_at=message.created_at, now_at=message.created_at)
    saved = TurnContext.from_dict(message.context_snapshot)
    if not location_enabled or (
        saved.location and saved.location.get("source") == "manual"
    ):
        return saved.without_location()
    return saved


def replayed_creation(
    db: Session, user: User, body: ContextRequest
) -> ChatSession | None:
    if not body.context_update or not body.browser_context_id:
        return None
    lock_account(db, user.id)
    receipt = db.get(
        ChatContextReceipt,
        (user.id, body.browser_context_id, body.context_update.update_id),
    )
    if receipt and receipt.created_session_id:
        return db.get(ChatSession, receipt.created_session_id)
    return None


def prepare_context(
    db: Session,
    user: User,
    session: ChatSession,
    body: ContextRequest,
    request: Request,
    *,
    message: Message | None = None,
    regenerate: bool = False,
    edited: bool = False,
    creating: bool = False,
) -> tuple[ContextAck | None, TurnContext | None]:
    account = lock_account(db, user.id)
    patch = body.context_update
    browser_id = body.browser_context_id
    browser = (
        db.get(ChatBrowserContext, (session.id, browser_id)) if browser_id else None
    )
    if browser_id and browser is None and not regenerate:
        parent = (
            db.get(ChatBrowserContext, (session.parent_session_id, browser_id))
            if session.parent_session_id
            else None
        )
        browser = ChatBrowserContext(
            session_id=session.id,
            browser_id=browser_id,
            timezone=parent.timezone if parent else None,
            location=parent.location if parent and account.location_enabled else None,
            location_at=parent.location_at
            if parent and account.location_enabled
            else None,
        )
        db.add(browser)

    now = datetime.now(UTC)
    if patch is not None:
        key = (account.id, browser_id, patch.update_id)
        if db.get(ChatContextReceipt, key) is None:
            if patch.location_enabled is not None:
                set_location_preference(db, account, patch.location_enabled)
            if browser is not None and not regenerate:
                if not account.location_enabled:
                    browser.location = None
                    browser.location_at = None
                if "timezone" in patch.model_fields_set:
                    browser.timezone = patch.timezone
                if "location" in patch.model_fields_set and account.location_enabled:
                    location = patch.location
                    normalized = (
                        browser_city(location)
                        if isinstance(location, BrowserLocation)
                        else None
                    )
                    browser.location = normalized.model_dump() if normalized else None
                    browser.location_at = now if normalized else None
            db.add(
                ChatContextReceipt(
                    user_id=account.id,
                    browser_id=browser_id,
                    update_id=patch.update_id,
                    created_session_id=session.id if creating else None,
                )
            )

    turn = None
    if regenerate and message is not None:
        turn = context_snapshot(message, location_enabled=account.location_enabled)
        timezone = turn.timezone
        location = (
            NormalizedLocation.model_validate(turn.location) if turn.location else None
        )
    else:
        timezone = browser.timezone if browser else None
        location = None
        if browser_id and account.location_enabled:
            if browser and browser.location:
                candidate = NormalizedLocation.model_validate(browser.location)
                if (
                    candidate.source == "browser"
                    and browser.location_at
                    and now - browser.location_at <= _BROWSER_LOCATION_TTL
                ):
                    location = candidate
            if location is None:
                location = ip_city(request)
        if message is not None:
            turn = TurnContext(
                message_at=now if edited else message.created_at,
                now_at=now,
                timezone=timezone,
                location=location.model_dump() if location else None,
            )
            message.context_snapshot = turn.as_dict()

    ack = (
        ContextAck(
            update_id=patch.update_id,
            timezone=timezone,
            location_enabled=account.location_enabled,
            location=location,
        )
        if patch
        else None
    )
    return ack, turn
