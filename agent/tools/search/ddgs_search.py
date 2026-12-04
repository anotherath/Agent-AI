"""Tìm nguồn web bằng DDGS."""

from __future__ import annotations

import logging
import os
from typing import Annotated, Literal

from ddgs import DDGS
from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field, StringConstraints

from agent.nodes.util.run_budget import call_timeout
from agent.tools.search.client import compact_ddgs_search_payload, to_tool_result
from agent.tools.search.descriptions import (
    DDGS_SEARCH,
    DDGS_SEARCH_MAX_RESULTS,
    DDGS_SEARCH_QUERY,
    DDGS_SEARCH_TIMELIMIT,
)

logger = logging.getLogger(__name__)
DEFAULT_MAX_RESULTS = 5
MAX_RESULTS = 10
TimeLimit = Literal["d", "w", "m", "y"]


class SearchInput(BaseModel):
    query: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)
    ] = Field(description=DDGS_SEARCH_QUERY)
    max_results: int = Field(
        default=DEFAULT_MAX_RESULTS,
        ge=1,
        le=MAX_RESULTS,
        description=DDGS_SEARCH_MAX_RESULTS,
    )
    timelimit: TimeLimit | None = Field(default=None, description=DDGS_SEARCH_TIMELIMIT)


def ddgs_search(
    query: str,
    max_results: int = DEFAULT_MAX_RESULTS,
    timelimit: TimeLimit | None = None,
) -> str:
    """Gọi DDGS và trả các kết quả có thể dẫn nguồn."""
    region = os.getenv("DDGS_REGION", "wt-wt").strip() or "wt-wt"
    backend = os.getenv("DDGS_BACKEND", "auto").strip() or "auto"
    try:
        client = DDGS(timeout=max(1, int(call_timeout("tool"))))
        results = client.text(
            query,
            max_results=max_results,
            region=region,
            backend=backend,
            timelimit=timelimit,
        )
        return to_tool_result(
            compact_ddgs_search_payload(
                query=query, results=results, max_results=max_results
            )
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("ddgs_search failed (%s)", type(exc).__name__)
        return to_tool_result(
            {
                "query": query,
                "results": [],
                "error": "DDGS không thể hoàn thành yêu cầu tìm kiếm.",
                "code": "tool_provider_error",
            }
        )


def get_ddgs_search_tool() -> StructuredTool:
    return StructuredTool.from_function(
        name="ddgs_search",
        description=DDGS_SEARCH,
        func=ddgs_search,
        args_schema=SearchInput,
    )
