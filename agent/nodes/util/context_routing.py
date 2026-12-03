"""Định tuyến trực tiếp các câu hỏi đơn giản đã có ngữ cảnh thời gian."""

import re
from datetime import timedelta

from agent.state import RouteDecision, ToolPick
from agent.tools.registry import resolve_tool_name
from agent.turn_context import active_turn_context

_TIME_QUERY = re.compile(
    r"(?:(?:bây giờ|hiện tại) (?:là )?mấy giờ(?: rồi)?"
    r"|mấy giờ rồi|what time is it(?: now)?)",
    re.IGNORECASE,
)
_LOCAL_WEATHER_QUERY = re.compile(
    r"(?:(hôm nay|tối nay|ngày mai) ở đây (?:có mưa không|thời tiết thế nào)"
    r"|(?:thời tiết|dự báo thời tiết) ở đây (hôm nay|tối nay|ngày mai))",
    re.IGNORECASE,
)


def context_route(query: str) -> dict | None:
    turn = active_turn_context.get()
    if turn is None:
        return None
    question = " ".join(query.casefold().strip().rstrip("?! .").split())
    if _TIME_QUERY.fullmatch(question):
        now = turn.local_time(turn.now_at)
        if now is None:
            answer = (
                "Which time zone should I use?"
                if question.startswith("what ")
                else "Bạn đang dùng múi giờ nào?"
            )
        elif question.startswith("what "):
            answer = f"It is {now:%H:%M} in {turn.timezone}."
        else:
            answer = f"Bây giờ là {now:%H:%M} theo múi giờ {turn.timezone}."
        return {
            "route": RouteDecision(
                route="direct", reason="turn_context", decided_by="context"
            ),
            "answer": answer,
        }

    weather = _LOCAL_WEATHER_QUERY.fullmatch(question)
    if not weather:
        return None
    location = turn.location
    local_message = turn.local_time(turn.message_at)
    if location is None or local_message is None:
        needed = (
            "thành phố và múi giờ"
            if location is None and local_message is None
            else "thành phố"
            if location is None
            else "múi giờ"
        )
        return {
            "route": RouteDecision(
                route="direct", reason="missing_context", decided_by="context"
            ),
            "answer": f"Bạn cho tôi biết {needed} để tra thời tiết được không?",
        }
    if resolve_tool_name("tavily_search") is None:
        return {
            "route": RouteDecision(
                route="direct", reason="search_unavailable", decided_by="context"
            ),
            "answer": "Tìm kiếm web hiện không khả dụng để kiểm tra dự báo thời tiết.",
        }
    period = weather.group(1) or weather.group(2)
    forecast_day = local_message.date()
    if period == "ngày mai":
        forecast_day += timedelta(days=1)
    place = ", ".join(
        dict.fromkeys(
            location[key]
            for key in ("city", "region", "country_code")
            if location.get(key)
        )
    )
    time_of_day = "buổi tối " if period == "tối nay" else ""
    return {
        "route": RouteDecision(
            route="single_tool", reason="contextual_weather", decided_by="context"
        ),
        "tool_pick": ToolPick(
            tool_name="tavily_search",
            tool_args={
                "query": (
                    f"Dự báo thời tiết mưa {time_of_day}{forecast_day.isoformat()} "
                    f"tại {place}"
                )
            },
        ),
    }
