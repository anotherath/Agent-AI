"""Kiểm thử schema và chuẩn hóa tin từ Yahoo Finance."""

import json
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from pydantic import ValidationError
from yfinance.exceptions import YFRateLimitError

from agent.tools.registry import get_tool, tool_result_paths_text

_TICKER = "agent.tools.finance.yfinance_news.yf.Ticker"
_SEARCH = "agent.tools.finance.yfinance_news.yf.Search"


def test_ticker_news_returns_citable_results():
    story = {
        "content": {
            "title": "Apple announces results",
            "canonicalUrl": {"url": "https://example.com/article"},
            "clickThroughUrl": {"url": "https://example.com/redirect"},
            "provider": {"displayName": "Example News"},
            "pubDate": "2026-12-03T16:30:00-05:00",
            "summary": "Short summary.",
        }
    }
    invalid = {
        "content": {"title": "Invalid link", "canonicalUrl": {"url": "file:///tmp/a"}}
    }
    with patch(_TICKER) as ticker:
        get_news = ticker.return_value.get_news
        get_news.return_value = [story, story, invalid]
        result = get_tool("yfinance_news").invoke({"ticker": " aapl "})

    ticker.assert_called_once_with("AAPL")
    get_news.assert_called_once_with(count=3)
    assert json.loads(result) == {
        "source": "Yahoo Finance",
        "ticker": "AAPL",
        "results": [
            {
                "title": "Apple announces results",
                "url": "https://example.com/article",
                "publisher": "Example News",
                "published_at": "2026-12-03T21:30:00+00:00",
                "summary": "Short summary.",
            }
        ],
    }
    assert "$stepN.results.0.url" in tool_result_paths_text()


def test_keyword_news_uses_search_and_max_results(monkeypatch):
    monkeypatch.setenv("AGENT_TOOL_TIMEOUT", "7")
    article = {
        "title": "Markets digest inflation report",
        "publisher": "Example News",
        "link": "https://example.com/inflation",
        "providerPublishTime": 1735689600,
    }
    with patch(_SEARCH, return_value=SimpleNamespace(news=[article])) as search:
        result = get_tool("yfinance_news").invoke(
            {"query": " inflation ", "max_results": 1}
        )
    search.assert_called_once_with(
        "inflation", max_results=1, news_count=1, lists_count=0, timeout=7
    )
    payload = json.loads(result)
    assert payload["query"] == "inflation"
    assert payload["results"][0]["published_at"] == "2025-01-01T00:00:00+00:00"


@pytest.mark.parametrize(
    "args",
    [
        {},
        {"ticker": "AAPL", "query": "Apple"},
        {"query": "  "},
        {"ticker": "https://example.com"},
        {"ticker": "AAPL", "max_results": 6},
    ],
)
def test_news_validates_lookup_before_network(args):
    with patch(_TICKER) as ticker, patch(_SEARCH) as search:
        with pytest.raises(ValidationError):
            get_tool("yfinance_news").invoke(args)
    ticker.assert_not_called()
    search.assert_not_called()


def test_news_distinguishes_empty_feed_from_provider_failure():
    tool = get_tool("yfinance_news")
    with patch(_TICKER) as ticker:
        ticker.return_value.get_news.return_value = []
        empty = json.loads(tool.invoke({"ticker": "FPT.VN"}))
        assert empty["results"] == []
        assert "error" not in empty

        ticker.return_value.get_news.side_effect = YFRateLimitError()
        error = json.loads(tool.invoke({"ticker": "FPT.VN"}))
        assert error["code"] == "tool_provider_error"
        assert error["results"] == []
