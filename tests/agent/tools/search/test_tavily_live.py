"""Live integration test Tavily — cần mạng + TAVILY_API_KEY."""

from __future__ import annotations

import json
import os

import pytest

from agent.tools.search.tavily_extract import get_tavily_extract_tool, tavily_extract
from tests.conftest import show_tool_result

pytestmark = pytest.mark.integration

_skip_no_key = pytest.mark.skipif(
    not os.getenv("TAVILY_API_KEY"),
    reason="Thiếu TAVILY_API_KEY trong .env",
)


@_skip_no_key
def test_live_tavily_extract_reads_url():
    tool = get_tavily_extract_tool()
    assert tool.name == "tavily_extract"

    data = json.loads(tavily_extract("https://example.com/"))
    show_tool_result("tavily_extract(example.com)", data)

    assert "error" not in data
    content = data.get("content") or ""
    assert len(content) > 20
    assert "example" in content.lower() or "domain" in content.lower()
