"""Tool registry theo nhóm thư mục."""

from __future__ import annotations

from langchain_core.tools import BaseTool

from agent.tools.calc import get_calc_tools
from agent.tools.document import get_document_tools
from agent.tools.finance import get_finance_tools
from agent.tools.search import get_ddgs_search_tool, get_search_tools
from agent.tools.timeutil import get_timeutil_tools
from agent.tools.weather import get_weather_tools


def get_tools(
    *, search_enabled: bool | None = None, extract_enabled: bool | None = None
) -> list[BaseTool]:
    """Trả về toàn bộ local tools sẵn sàng bind vào agent/graph.

    get_document_tools dùng riêng cho chuyển đổi tài liệu.
    """
    return [
        *(
            get_search_tools(extract_enabled=extract_enabled)
            if search_enabled is not False
            else []
        ),
        *get_finance_tools(),
        *get_weather_tools(),
        *get_calc_tools(),
        *get_timeutil_tools(),
        # *get_document_tools(),
    ]


__all__ = [
    "get_tools",
    "get_search_tools",
    "get_ddgs_search_tool",
    "get_finance_tools",
    "get_weather_tools",
    "get_calc_tools",
    "get_timeutil_tools",
    "get_document_tools",
]
