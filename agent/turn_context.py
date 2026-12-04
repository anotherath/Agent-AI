"""Mốc thời gian và khu vực đã được backend chốt cho một lượt."""

import json
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, replace
from datetime import datetime
from zoneinfo import ZoneInfo

from agent.prompts.turn_context import TURN_CONTEXT_SYSTEM


@dataclass(frozen=True)
class TurnContext:
    message_at: datetime
    now_at: datetime
    timezone: str | None = None
    location: dict[str, str | None] | None = None

    def as_dict(self) -> dict:
        return {
            "message_at": self.message_at.isoformat(),
            "now_at": self.now_at.isoformat(),
            "timezone": self.timezone,
            "location": self.location,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "TurnContext":
        return cls(
            message_at=datetime.fromisoformat(data["message_at"]),
            now_at=datetime.fromisoformat(data["now_at"]),
            timezone=data.get("timezone"),
            location=data.get("location"),
        )

    def without_location(self) -> "TurnContext":
        return replace(self, location=None)

    def local_time(self, instant: datetime) -> datetime | None:
        return instant.astimezone(ZoneInfo(self.timezone)) if self.timezone else None


active_turn_context: ContextVar[TurnContext | None] = ContextVar(
    "active_turn_context", default=None
)


@contextmanager
def turn_context_scope(context: TurnContext | None):
    token = active_turn_context.set(context)
    try:
        yield
    finally:
        active_turn_context.reset(token)


def turn_context_hint() -> str:
    """Dữ kiện của lượt cho định tuyến, lập kế hoạch và trả lời."""
    turn = active_turn_context.get()
    if turn is None:
        return ""
    local_message = turn.local_time(turn.message_at)
    local_now = turn.local_time(turn.now_at)
    facts = {
        "message_at_utc": turn.message_at.isoformat(),
        "now_at_utc": turn.now_at.isoformat(),
        "timezone": turn.timezone,
        "message_local_date": local_message.date().isoformat()
        if local_message
        else None,
        "now_local": local_now.isoformat() if local_now else None,
        "location": turn.location,
    }
    return TURN_CONTEXT_SYSTEM.format(facts=json.dumps(facts, ensure_ascii=False))
