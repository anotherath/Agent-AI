"""Tool: time_now — thời gian hiện tại."""

from __future__ import annotations

from datetime import datetime

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from agent.tools.timeutil.core import format_payload, get_tz, to_tool_result
from agent.tools.timeutil.descriptions import TIME_NOW, TIME_NOW_TIMEZONE
from agent.turn_context import active_turn_context


class NowInput(BaseModel):
    timezone: str | None = Field(default=None, description=TIME_NOW_TIMEZONE)


def time_now(timezone: str | None = None) -> str:
    """Lấy now theo timezone."""
    try:
        turn = active_turn_context.get()
        timezone = timezone or (turn.timezone if turn else None) or "UTC"
        tz = get_tz(timezone)
        now = turn.now_at.astimezone(tz) if turn else datetime.now(tz=tz)
        return to_tool_result({"now": format_payload(now)})
    except Exception as exc:  # noqa: BLE001
        return to_tool_result({"error": str(exc)})


def get_time_now_tool() -> StructuredTool:
    return StructuredTool.from_function(
        name="time_now",
        description=TIME_NOW,
        func=time_now,
        args_schema=NowInput,
    )
