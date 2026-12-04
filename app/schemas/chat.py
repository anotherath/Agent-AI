"""Chat session / message API schemas."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
)

from agent.reasoning import Reasoning
from app.schemas.chat_context import ContextAck, ContextRequest


class ChatSessionCreate(ContextRequest):
    title: str | None = None
    project_id: uuid.UUID | None = None


class ChatSessionUpdate(BaseModel):
    title: str | None = None


class ChatLastUsed(BaseModel):
    model_config = ConfigDict(frozen=True)

    model: str
    reasoning: Reasoning | None
    used_at: AwareDatetime

    @field_validator("reasoning", mode="before")
    @classmethod
    def read_reasoning(cls, value: Any) -> Reasoning | None:
        # Metadata cũ có thể chứa giá trị không còn đúng schema.
        if value is None:
            return None
        try:
            return Reasoning.model_validate(value)
        except ValidationError:
            return None

    @field_validator("used_at")
    @classmethod
    def normalize_used_at(cls, value: datetime) -> datetime:
        return value.astimezone(UTC)


class ChatSessionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID | None
    title: str | None
    context_ack: ContextAck | None = None
    is_main: bool
    is_pinned: bool
    pinned_at: datetime | None
    run_status: Literal["idle", "running", "completed", "error"] = "idle"
    active_run_id: uuid.UUID | None = None
    last_used: ChatLastUsed | None = None
    last_read_at: datetime | None = None
    last_message_at: datetime | None = None
    has_unread: bool = False
    parent_session_id: uuid.UUID | None
    forked_from_message_id: uuid.UUID | None
    created_at: datetime
    updated_at: datetime


class ChatSessionListOut(BaseModel):
    items: list[ChatSessionOut]
    total: int
    limit: int
    offset: int
    has_more: bool


class SessionSearchHitOut(BaseModel):
    session: ChatSessionOut
    match_in: Literal["title", "message"]
    snippet: str
    message_id: uuid.UUID | None = None


class SessionSearchOut(BaseModel):
    items: list[SessionSearchHitOut]
    total: int
    limit: int
    offset: int
    has_more: bool
    q: str
    scope: Literal["all", "title", "messages"]


class ForkRequest(BaseModel):
    forked_from_message_id: uuid.UUID
    # title luôn null khi fork → auto-title như main ở tin đầu trên sub


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    session_id: uuid.UUID
    parent_message_id: uuid.UUID | None = None
    role: str
    content: str
    metadata: dict[str, Any] | None = Field(
        default=None,
        validation_alias="metadata_",
        serialization_alias="metadata",
    )
    created_at: datetime


class ChatModelRequest(ContextRequest):
    model: str | None = Field(default=None, description="Catalog id provider:name")
    reasoning: Reasoning | None = None


class MessageRegenerateRequest(ChatModelRequest):
    """Optional override; default = latest user message on the session."""

    user_message_id: uuid.UUID | None = None


class ChatMessageCreate(ChatModelRequest):
    content: str = Field(min_length=1)
    file_ids: list[uuid.UUID] | None = None  # reserved; ignored this phase


class MessageEditRequest(ChatModelRequest):
    content: str = Field(min_length=1)


class AskFromSelectionRequest(ChatModelRequest):
    message_id: uuid.UUID
    selected_text: str = Field(min_length=1)
    question: str = Field(min_length=1)
    target: Literal["main", "subsession"]
