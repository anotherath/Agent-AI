"""Lookup tool theo tên + catalog mô tả cho planner."""

from __future__ import annotations

from functools import lru_cache

from langchain_core.tools import BaseTool

from agent.tools import get_tools
from agent.tools.search.client import tavily_api_key
from agent.turn_context import active_turn_context


def get_tool_map() -> dict[str, BaseTool]:
    turn = active_turn_context.get()
    return _get_tool_map(bool(tavily_api_key()), bool(turn and turn.timezone))


@lru_cache(maxsize=4)
def _get_tool_map(extract_enabled: bool, clock_known: bool) -> dict[str, BaseTool]:
    return {
        tool.name: tool
        for tool in get_tools(extract_enabled=extract_enabled)
        if not (clock_known and tool.name == "time_now")
    }


def get_tool(name: str) -> BaseTool:
    tool = get_tool_map().get(name)
    if tool is None:
        raise KeyError(f"Unknown tool: {name}")
    return tool


def known_tool_names() -> set[str]:
    return set(get_tool_map().keys())


def known_tool_names_sorted() -> list[str]:
    return sorted(known_tool_names())


def resolve_tool_name(name: str | None) -> str | None:
    """Exact match với registry."""
    if not name:
        return None
    key = name.strip()
    return key if key in get_tool_map() else None


def tool_catalog_text() -> str:
    """Catalog tool dùng trong prompt."""
    blocks: list[str] = []
    for tool in get_tool_map().values():
        desc = (tool.description or "").strip()
        if desc:
            blocks.append(f"- {tool.name}:\n{desc}")
        else:
            blocks.append(f"- {tool.name}")
    return "\n\n".join(blocks) if blocks else "(không có tool)"


def tool_result_paths_text() -> str:
    """Catalog path `$stepN.*` của tool đang đăng ký — tách khỏi description."""
    from agent.tools.result_paths import tool_result_paths_text as _paths_text

    return _paths_text(list(get_tool_map()))


def clear_tool_map_cache() -> None:
    _get_tool_map.cache_clear()


__all__ = [
    "get_tool_map",
    "get_tool",
    "known_tool_names",
    "known_tool_names_sorted",
    "resolve_tool_name",
    "tool_catalog_text",
    "tool_result_paths_text",
    "clear_tool_map_cache",
]
