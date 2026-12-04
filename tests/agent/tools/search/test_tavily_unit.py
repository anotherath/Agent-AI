"""Unit tests Tavily — không gọi API thật."""

from __future__ import annotations

import json
from unittest.mock import MagicMock

import pytest

from agent.tools.search import tavily_extract as tavily_extract_mod
from agent.tools.search.tavily_extract import get_tavily_extract_tool, tavily_extract


def test_tavily_extract_requires_api_key(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    with pytest.raises(ValueError, match="TAVILY_API_KEY"):
        get_tavily_extract_tool()


def test_tavily_extract_metadata(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test-key")
    tool = get_tavily_extract_tool()

    assert tool.name == "tavily_extract"
    assert "URL" in tool.description or "url" in tool.description.lower()
    assert "url" in tool.args_schema.model_json_schema()["properties"]


def test_tavily_extract_mocked(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test-key")

    fake_client = MagicMock()
    fake_client.extract.return_value = {
        "results": [
            {
                "url": "https://example.com/a",
                "raw_content": (
                    "[![logo](https://cdn.example.com/logo.png)](https://example.com/)\n\n"
                    "Đăng nhập\n\n"
                    "# Hello\n\n"
                    "SJC Mua **136,000** Bán **139,000**\n\n"
                    "[Share](javascript:void(0);)\n"
                    "https://cdn.example.com/banner.jpg\n"
                ),
                "title": "Example",
            }
        ],
        "failed_results": [],
    }

    monkeypatch.setattr(tavily_extract_mod, "TavilyClient", lambda api_key: fake_client)

    data = json.loads(tavily_extract("https://example.com/a"))
    assert "error" not in data
    assert data["url"] == "https://example.com/a"
    assert data["title"] == "Example"
    assert "results" not in data
    assert "Hello" in data["content"]
    assert "136,000" in data["content"]
    assert "![logo]" not in data["content"]
    assert "javascript:" not in data["content"]
    assert "Đăng nhập" not in data["content"]
    assert "banner.jpg" not in data["content"]
    fake_client.extract.assert_called_once()


def test_clean_extract_text_unit():
    from agent.tools.search.client import clean_extract_text

    raw = "![x](https://a.com/x.png)\n\nGiá vàng\n\n[Share](javascript:void(0);)\n"
    out = clean_extract_text(raw)
    assert "Giá vàng" in out
    assert "javascript" not in out
    assert "![" not in out
