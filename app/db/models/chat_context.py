"""Trạng thái ngữ cảnh trình duyệt và mã cập nhật đã nhận."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class ChatBrowserContext(Base):
    __tablename__ = "chat_browser_contexts"

    session_id: Mapped[UUID] = mapped_column(
        ForeignKey("chat_sessions.id", ondelete="CASCADE"), primary_key=True
    )
    browser_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    timezone: Mapped[str | None] = mapped_column(String(128))
    location: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    location_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ChatContextReceipt(Base):
    __tablename__ = "chat_context_receipts"

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    browser_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    update_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    created_session_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("chat_sessions.id", ondelete="CASCADE"), index=True
    )
