"""Lượt chat chạy nền; các worker chia sẻ trạng thái và replay SSE qua PostgreSQL."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import aclosing
from dataclasses import dataclass
from time import monotonic
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agent.errors import AgentError, EmptyAnswerError
from agent.models import llm_model_scope
from agent.nodes.util.run_budget import RunTimeout, budget_scope
from agent.reasoning import Reasoning
from agent.turn_context import TurnContext
from app.db.models import ChatRunRecord, ChatSession, Message, User
from app.db.session import SessionLocal
from app.schemas.chat import ChatLastUsed
from app.schemas.chat_context import ContextAck
from app.services import chat_run_store as store
from app.services import chat_sessions as chat_svc
from app.services.agent_run import iter_agent_events
from app.services.chat_context import context_snapshot
from app.services.errors import ConflictError, NotFoundError
from app.services.messages import add_message, messages_to_agent_history
from app.services.selection_directives import expand_selection_directives
from app.services.session_title import generate_session_title, should_autotitle

logger = logging.getLogger(__name__)
_tasks: set[asyncio.Task] = set()


@dataclass(frozen=True)
class ChatRun:
    run_id: UUID
    session_id: UUID
    user_id: UUID
    user_message_id: UUID
    owner: UUID
    last_used: ChatLastUsed
    context_ack: ContextAck | None = None
    turn_context: TurnContext | None = None
    browser_context_id: str | None = None


def _background(coro) -> None:
    task = asyncio.create_task(coro)
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)


def lock_chat_session(db: Session, user_id: UUID, session_id: UUID) -> ChatSession:
    session = chat_svc.get_owned_session(db, user_id, session_id)
    if session.parent_session_id:
        store.locked_session(db, session.parent_session_id)
    locked = store.locked_session(db, session.id)
    if locked is None:
        raise NotFoundError("Chat session not found")
    return locked


def heal_stale_run_state(db: Session, session: ChatSession) -> ChatSession:
    if session.run_status == "running":
        # Read endpoints heal in a separate transaction.
        with SessionLocal() as side, side.begin():
            locked = store.locked_session(side, session.id)
            if locked:
                store.expire_session_run(side, locked)
        db.refresh(session)
    return session


def ensure_session_idle(db: Session, session: ChatSession) -> None:
    store.expire_session_run(db, session)
    if session.run_status == "running":
        raise ConflictError("Session already has an active run")


def get_run(db: Session, run_id: UUID) -> ChatRunRecord | None:
    row = db.get(ChatRunRecord, run_id)
    if row and row.finished_at and row.finished_at < store.clock(db) - store.RETENTION:
        return None
    return row


async def start_chat_run(
    db: Session,
    *,
    session: ChatSession,
    user_message_id: UUID,
    model: str,
    reasoning: Reasoning | None = None,
    context_ack: ContextAck | None = None,
    turn_context: TurnContext | None = None,
    browser_context_id: str | None = None,
) -> UUID:
    # The API locks the session before writing or editing the user message.
    ensure_session_idle(db, session)
    used_at = store.clock(db)
    run = ChatRun(
        uuid4(),
        session.id,
        session.user_id,
        user_message_id,
        uuid4(),
        last_used=ChatLastUsed(model=model, reasoning=reasoning, used_at=used_at),
        context_ack=context_ack,
        turn_context=turn_context,
        browser_context_id=browser_context_id,
    )
    db.add(
        ChatRunRecord(
            id=run.run_id,
            session_id=run.session_id,
            user_id=run.user_id,
            user_message_id=run.user_message_id,
            owner=run.owner,
            status="running",
            lease_until=used_at + store.LEASE,
        )
    )
    session.run_status = "running"
    session.active_run_id = run.run_id
    session.last_used = run.last_used.model_dump(mode="json")
    db.commit()
    _background(_execute_run(run))
    return run.run_id


def _run_inputs(run: ChatRun):
    with SessionLocal() as db:
        session = db.get(ChatSession, run.session_id)
        message = db.get(Message, run.user_message_id)
        account = db.get(User, run.user_id)
        if session is None or message is None or account is None:
            raise NotFoundError("Run context missing")
        turn = run.turn_context or context_snapshot(
            message, location_enabled=account.location_enabled
        )
        if not account.location_enabled:
            turn = turn.without_location()
        history = []
        for row in chat_svc.assemble_context_messages(db, session):
            if row.id == message.id:
                break
            history.append(row)
        count = db.scalar(
            select(func.count())
            .select_from(Message)
            .where(Message.session_id == session.id)
        )
        return (
            expand_selection_directives(message.content),
            messages_to_agent_history(history),
            should_autotitle(session, message_count=count or 0),
            turn,
            account.location_enabled,
        )


def _complete(
    run: ChatRun, *, content: str = "", steps=None, error: dict | None = None
):
    with SessionLocal() as db, db.begin():
        session = store.locked_session(db, run.session_id)
        row = store.owned_run(db, run.run_id, run.owner)
        if session is None or session.active_run_id != row.id:
            raise store.LeaseLost()
        if error is not None:
            store.append_event(db, row, "error", {**error, "run_id": str(row.id)})
        else:
            metadata = {
                "run_id": str(row.id),
                "steps": steps,
                "model": run.last_used.model,
            }
            if run.last_used.reasoning is not None:
                metadata["reasoning"] = run.last_used.reasoning.model_dump()
            assistant = add_message(
                db,
                session,
                role="assistant",
                content=content,
                metadata=metadata,
                parent_message_id=run.user_message_id,
            )
            store.append_event(
                db,
                row,
                "message_completed",
                {
                    "assistant_message_id": str(assistant.id),
                    "content": content,
                },
            )
        store.finish(db, session, row, ok=error is None)


async def _lease_heartbeat(run: ChatRun, worker: asyncio.Task) -> None:
    try:
        while True:
            await asyncio.sleep(5)
            await asyncio.to_thread(store.renew, run.run_id, run.owner)
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        logger.warning(
            "Chat run %s lost heartbeat (%s)", run.run_id, type(exc).__name__
        )
        worker.cancel()


def _save_title(run: ChatRun, title: str) -> None:
    with SessionLocal() as db, db.begin():
        session = store.locked_session(db, run.session_id)
        row = store.owned_run(db, run.run_id, run.owner)
        if title and session and not session.title and session.active_run_id == row.id:
            session.title = title
            store.append_event(
                db,
                row,
                "session_updated",
                {
                    "session_id": str(run.session_id),
                    "title": title,
                },
            )


async def _update_title(run: ChatRun, query: str) -> None:
    try:
        with llm_model_scope(run.last_used.model):
            title = await asyncio.to_thread(generate_session_title, query)
        await asyncio.to_thread(_save_title, run, title)
    except Exception as exc:
        logger.warning("Chat run %s title failed (%s)", run.run_id, type(exc).__name__)


async def _produce(
    run: ChatRun, query: str, history: list, turn: TurnContext, queue: asyncio.Queue
) -> None:
    try:
        stream = iter_agent_events(
            query=query,
            user_id=str(run.user_id),
            history=history,
            run_id=str(run.run_id),
            session_id=str(run.session_id),
            model=run.last_used.model,
            reasoning=run.last_used.reasoning,
            turn_context=turn,
        )
        async with aclosing(stream):
            async for evt in stream:
                await queue.put(evt)
    except Exception as exc:
        await queue.put(exc)
    else:
        await queue.put(None)


async def _consume(run: ChatRun, query: str, history: list, turn: TurnContext, publish):
    queue: asyncio.Queue = asyncio.Queue(maxsize=32)
    producer = asyncio.create_task(_produce(run, query, history, turn, queue))
    chunks: list[str] = []
    chunk_chars = 0
    first_text: float | None = None
    flush_at = 0.0
    completion = None

    async def flush():
        nonlocal chunk_chars
        if chunks:
            await publish("message_delta", {"delta": "".join(chunks)})
            chunks.clear()
            chunk_chars = 0

    try:
        while True:
            if chunks and (chunk_chars >= 2048 or monotonic() >= flush_at):
                await flush()
            try:
                evt = (
                    await asyncio.wait_for(queue.get(), max(0, flush_at - monotonic()))
                    if chunks
                    else await queue.get()
                )
            except TimeoutError:
                await flush()
                continue
            if evt is None:
                break
            if isinstance(evt, Exception):
                raise evt
            name = evt["event"]
            data = evt.get("data") or {}
            if name == "message_delta":
                delta = str(data.get("delta") or "")
                if not delta:
                    continue
                if first_text is None:
                    await publish(name, {"delta": delta})
                    first_text = monotonic()
                else:
                    if not chunks:
                        flush_at = monotonic() + 0.1
                    chunks.append(delta)
                    chunk_chars += len(delta)
                continue
            await flush()
            if name == "message_completed":
                completion = data
            elif name == "error":
                return None, data, first_text
            else:
                await publish(name, data)
        await flush()
        return completion, None, first_text
    finally:
        if not producer.done():
            producer.cancel()
        await asyncio.gather(producer, return_exceptions=True)


async def _execute_run(run: ChatRun) -> None:
    started = monotonic()
    first_text = None
    title = None
    heartbeat = asyncio.create_task(_lease_heartbeat(run, asyncio.current_task()))

    async def publish(event, data):
        await asyncio.to_thread(store.publish, run.run_id, run.owner, event, data)

    try:
        with budget_scope() as budget:
            try:
                async with asyncio.timeout(budget.remaining()):
                    (
                        query,
                        history,
                        needs_title,
                        turn,
                        location_enabled,
                    ) = await asyncio.to_thread(_run_inputs, run)
                    ack = run.context_ack.model_dump() if run.context_ack else None
                    if ack is not None and not location_enabled:
                        ack.update(location_enabled=False, location=None)
                    await publish(
                        "run_started",
                        {
                            "run_id": str(run.run_id),
                            "session_id": str(run.session_id),
                            "user_message_id": str(run.user_message_id),
                            "last_used": run.last_used.model_dump(mode="json"),
                            "chat_context": {
                                "timezone": turn.timezone,
                                "location_enabled": location_enabled,
                                "location": turn.location,
                            },
                            **({"context_ack": ack} if ack is not None else {}),
                            **(
                                {"browser_context_id": run.browser_context_id}
                                if run.browser_context_id
                                else {}
                            ),
                        },
                    )
                    if needs_title:
                        title = asyncio.create_task(_update_title(run, query))
                    completion, error, first_text = await _consume(
                        run, query, history, turn, publish
                    )
                    if error is None and title is not None:
                        # Remaining title work must not delay a successful answer.
                        await asyncio.wait({title}, timeout=0.35)
            except TimeoutError:
                raise RunTimeout() from None
            finally:
                logger.info(
                    "Agent run %s model_calls=%s tool_calls=%s "
                    "ttft_ms=%s elapsed_ms=%s",
                    run.run_id,
                    budget.model_calls,
                    budget.tool_calls,
                    round(1000 * (first_text - started)) if first_text else None,
                    round(1000 * (monotonic() - started)),
                )
        if error is not None:
            await asyncio.to_thread(_complete, run, error=error)
        else:
            content = str((completion or {}).get("content") or "")
            if not content.strip():
                raise EmptyAnswerError()
            await asyncio.to_thread(
                _complete,
                run,
                content=content,
                steps=(completion or {}).get("steps") or [],
            )
    except store.LeaseLost:
        pass  # The new owner or recovery transaction owns terminal SSE events.
    except (Exception, asyncio.CancelledError) as exc:
        logger.warning("Chat run %s ended with %s", run.run_id, type(exc).__name__)
        error = exc if isinstance(exc, AgentError) else AgentError()
        try:
            await asyncio.to_thread(
                _complete, run, error={"code": error.code, "detail": error.detail}
            )
        except store.LeaseLost:
            pass
        if isinstance(exc, asyncio.CancelledError):
            raise
    finally:
        pending = [task for task in (heartbeat, title) if task is not None]
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)


async def iter_run_events(
    run_id: UUID, after: int = 0
) -> AsyncIterator[tuple[int, str, dict]]:
    while True:
        reply = await asyncio.to_thread(store.replay, run_id, after)
        if reply is None:
            raise NotFoundError("Run not found")
        status, events = reply
        if not events and status != "running":
            return
        for sequence, name, data in events:
            yield sequence, name, data
            after = sequence
            if name == "done":
                return
        if len(events) < store.REPLAY_BATCH:
            await asyncio.sleep(0.15)


async def maintain_runs() -> None:
    while True:
        try:
            await asyncio.to_thread(store.maintain)
        except Exception as exc:
            logger.warning("SSE maintenance failed (%s)", type(exc).__name__)
        await asyncio.sleep(5)
