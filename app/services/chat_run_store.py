"""Giao dịch dành cho quyền chạy, replay SSE và phục hồi worker."""

from datetime import timedelta
from uuid import UUID

from app.db.session import SessionLocal
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.db.models import ChatRunEvent, ChatRunRecord, ChatSession, User

LEASE = timedelta(seconds=30)
RETENTION = timedelta(minutes=10)
REPLAY_BATCH = 50


class LeaseLost(Exception):
    """Worker hiện tại không còn giữ lượt chạy."""


def clock(db: Session):
    return db.scalar(select(func.clock_timestamp()))


def locked_session(db: Session, session_id: UUID) -> ChatSession | None:
    return db.scalar(
        select(ChatSession)
        .where(ChatSession.id == session_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


def _locked_run(db: Session, run_id: UUID) -> ChatRunRecord | None:
    return db.scalar(
        select(ChatRunRecord)
        .where(ChatRunRecord.id == run_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


def owned_run(db: Session, run_id: UUID, owner: UUID) -> ChatRunRecord:
    row = _locked_run(db, run_id)
    if (
        row is None
        or row.owner != owner
        or row.status != "running"
        or row.lease_until <= clock(db)
    ):
        raise LeaseLost()
    return row


def append_event(db: Session, row: ChatRunRecord, event: str, data: dict) -> None:
    row.last_sequence += 1
    db.add(
        ChatRunEvent(
            run_id=row.id, sequence=row.last_sequence, event=event, payload=data
        )
    )


def finish(db: Session, session: ChatSession, row: ChatRunRecord, *, ok: bool) -> None:
    status = "ok" if ok else "error"
    append_event(db, row, "done", {"run_id": str(row.id), "status": status})
    row.status = status
    row.finished_at = clock(db)
    if session.active_run_id == row.id:
        session.active_run_id = None
        session.run_status = "completed" if ok else "error"
        session.updated_at = row.finished_at


def expire_session_run(db: Session, session: ChatSession) -> None:
    if session.run_status != "running":
        return
    row = _locked_run(db, session.active_run_id) if session.active_run_id else None
    if row is None:
        session.run_status = "idle"
        session.active_run_id = None
    elif row.status == "running" and row.lease_until <= clock(db):
        append_event(
            db,
            row,
            "error",
            {
                "run_id": str(row.id),
                "code": "run_interrupted",
                "detail": "Worker đã dừng. Bạn có thể tạo lại câu trả lời.",
            },
        )
        finish(db, session, row, ok=False)


def publish(run_id: UUID, owner: UUID, event: str, data: dict) -> None:
    with SessionLocal() as db, db.begin():
        append_event(db, owned_run(db, run_id, owner), event, data)


def renew(run_id: UUID, owner: UUID) -> None:
    with SessionLocal() as db, db.begin():
        owned_run(db, run_id, owner).lease_until = clock(db) + LEASE


def replay(run_id: UUID, sequence: int):
    with SessionLocal() as db, db.begin():
        row = db.get(ChatRunRecord, run_id)
        if row is None or (row.finished_at and row.finished_at < clock(db) - RETENTION):
            return None
        if row.status == "running" and row.lease_until <= clock(db):
            session = locked_session(db, row.session_id)
            if session is not None:
                expire_session_run(db, session)
                db.flush()
                db.refresh(row)
        events = db.scalars(
            select(ChatRunEvent)
            .where(ChatRunEvent.run_id == run_id, ChatRunEvent.sequence > sequence)
            .order_by(ChatRunEvent.sequence)
            .limit(REPLAY_BATCH)
        ).all()
        replayed = []
        for item in events:
            data = item.payload
            if item.event == "run_started":
                enabled = db.scalar(
                    select(User.location_enabled).where(User.id == row.user_id)
                )
                if not enabled:
                    data = dict(data)
                    for key in ("chat_context", "context_ack"):
                        if key in data:
                            data[key] = {
                                **data[key],
                                "location_enabled": False,
                                "location": None,
                            }
            replayed.append((item.sequence, item.event, data))
        return row.status, replayed


def maintain() -> None:
    with SessionLocal() as db, db.begin():
        now = clock(db)
        sessions = db.scalars(
            select(ChatSession)
            .join(ChatRunRecord, ChatSession.active_run_id == ChatRunRecord.id)
            .where(ChatRunRecord.status == "running", ChatRunRecord.lease_until <= now)
            .order_by(ChatSession.id)
            .limit(50)
            .with_for_update(of=ChatSession, skip_locked=True)
        ).all()
        for session in sessions:
            expire_session_run(db, session)
        expired = (
            select(ChatRunRecord.id)
            .where(ChatRunRecord.finished_at < now - RETENTION)
            .limit(200)
        )
        db.execute(delete(ChatRunRecord).where(ChatRunRecord.id.in_(expired)))
