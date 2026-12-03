"""Tavily Extract — đọc nội dung trang theo URL (đã làm sạch)."""

from __future__ import annotations

from typing import Any, Literal

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field
from tavily import TavilyClient

from agent.nodes.util.run_budget import call_timeout
from agent.tools.search.client import (
    compact_tavily_extract_payload,
    require_api_key,
    tavily_failure,
    to_tool_result,
)
from agent.tools.search.descriptions import (
    TAVILY_EXTRACT,
    TAVILY_EXTRACT_EXTRACT_DEPTH,
    TAVILY_EXTRACT_FORMAT,
    TAVILY_EXTRACT_URL,
)

ExtractDepth = Literal["basic", "advanced"]
ContentFormat = Literal["markdown", "text"]


class ExtractInput(BaseModel):
    url: str = Field(description=TAVILY_EXTRACT_URL)
    extract_depth: ExtractDepth = Field(
        default="basic",
        description=TAVILY_EXTRACT_EXTRACT_DEPTH,
    )
    format: ContentFormat = Field(
        default="markdown",
        description=TAVILY_EXTRACT_FORMAT,
    )


def tavily_extract(
    url: str,
    extract_depth: ExtractDepth = "basic",
    format: ContentFormat = "markdown",
) -> str:
    """Gọi Tavily Extract cho một URL; trả JSON string đã clean."""
    try:
        client = TavilyClient(api_key=require_api_key())
        raw = client.extract(
            urls=url.strip(),
            timeout=call_timeout("tool"),
            extract_depth=extract_depth,
            format=format,
        )
        results = raw.get("results") or []
        if not results:
            return to_tool_result(
                {
                    "error": "Extract thất bại",
                    "url": url,
                    "code": "tool_failed",
                }
            )
        item: dict[str, Any] | None = None
        if results and isinstance(results[0], dict):
            item = results[0]
        content = ""
        title = None
        if item is not None:
            content = str(item.get("raw_content") or item.get("content") or "")
            title = item.get("title")
        return to_tool_result(
            compact_tavily_extract_payload(
                url=url,
                title=title if isinstance(title, str) else None,
                content=content,
                extract_depth=extract_depth,
                format=format,
            )
        )
    except Exception as exc:  # noqa: BLE001
        return to_tool_result({**tavily_failure("tavily_extract", exc), "url": url})


def get_tavily_extract_tool() -> StructuredTool:
    require_api_key()
    return StructuredTool.from_function(
        name="tavily_extract",
        description=TAVILY_EXTRACT,
        func=tavily_extract,
        args_schema=ExtractInput,
    )
