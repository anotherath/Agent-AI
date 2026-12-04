"""Tool tìm kiếm DDGS và đọc URL qua Tavily."""

from __future__ import annotations

from langchain_core.tools import BaseTool

from agent.tools.search.client import tavily_api_key
from agent.tools.search.ddgs_search import get_ddgs_search_tool
from agent.tools.search.tavily_extract import get_tavily_extract_tool


def get_search_tools(*, extract_enabled: bool | None = None) -> list[BaseTool]:
    if extract_enabled is None:
        extract_enabled = bool(tavily_api_key())
    tools: list[BaseTool] = [get_ddgs_search_tool()]
    if extract_enabled:
        tools.append(get_tavily_extract_tool())
    return tools


__all__ = [
    "get_search_tools",
    "get_ddgs_search_tool",
    "get_tavily_extract_tool",
]
