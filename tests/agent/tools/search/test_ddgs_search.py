from __future__ import annotations

import json
from unittest.mock import patch

import pytest
from pydantic import ValidationError

from agent.tools.registry import get_tool


def test_ddgs_search_returns_citable_results_without_tavily(monkeypatch):
    monkeypatch.setenv("TAVILY_API_KEY", "")
    monkeypatch.setenv("DDGS_REGION", "vn-vi")
    monkeypatch.setenv("DDGS_BACKEND", "duckduckgo")
    monkeypatch.setenv("AGENT_TOOL_TIMEOUT", "7")

    tool = get_tool("ddgs_search")
    with patch("agent.tools.search.ddgs_search.DDGS") as client:
        search = client.return_value.text
        search.return_value = [
            {
                "title": "Python",
                "href": "https://python.org",
                "body": " Official  site ",
            },
            {"title": "Duplicate", "href": "https://python.org"},
            {"title": "Invalid URL", "href": "file:///example"},
        ]
        output = json.loads(tool.invoke({"query": " Python ", "timelimit": "w"}))

    client.assert_called_once_with(timeout=7)
    search.assert_called_once_with(
        "Python", max_results=5, region="vn-vi", backend="duckduckgo", timelimit="w"
    )
    assert output == {
        "query": "Python",
        "results": [
            {"title": "Python", "url": "https://python.org", "content": "Official site"}
        ],
    }


def test_ddgs_search_reports_provider_errors():
    tool = get_tool("ddgs_search")
    with patch("agent.tools.search.ddgs_search.DDGS") as client:
        client.return_value.text.side_effect = TimeoutError("private diagnostic")
        output = json.loads(tool.invoke({"query": "Python"}))
        assert output["code"] == "tool_provider_error"
        assert "private diagnostic" not in output["error"]

    with pytest.raises(ValidationError):
        tool.invoke({"query": "  "})
    with pytest.raises(ValidationError):
        tool.invoke({"query": "Python", "max_results": 11})
