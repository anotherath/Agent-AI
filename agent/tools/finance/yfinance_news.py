"""Lấy tin tài chính theo mã hoặc từ khóa trên Yahoo Finance."""

from __future__ import annotations

import json
import logging
from typing import Annotated, Self

import yfinance as yf
from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field, StringConstraints, model_validator

from agent.nodes.util.run_budget import call_timeout
from agent.tools.finance.client import compact_yahoo_news_payload
from agent.tools.finance.descriptions import (
    YFINANCE_NEWS,
    YFINANCE_NEWS_MAX_RESULTS,
    YFINANCE_NEWS_QUERY,
    YFINANCE_NEWS_TICKER,
)

logger = logging.getLogger(__name__)
DEFAULT_MAX_RESULTS = 3
MAX_RESULTS = 5


class NewsInput(BaseModel):
    ticker: (
        Annotated[
            str,
            StringConstraints(
                strip_whitespace=True,
                to_upper=True,
                max_length=24,
                pattern=r"^\^?[A-Za-z0-9][A-Za-z0-9._=-]*$",
            ),
        ]
        | None
    ) = Field(default=None, description=YFINANCE_NEWS_TICKER)
    query: (
        Annotated[
            str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
        ]
        | None
    ) = Field(default=None, description=YFINANCE_NEWS_QUERY)
    max_results: int = Field(
        default=DEFAULT_MAX_RESULTS,
        ge=1,
        le=MAX_RESULTS,
        description=YFINANCE_NEWS_MAX_RESULTS,
    )

    @model_validator(mode="after")
    def validate_lookup(self) -> Self:
        if (self.ticker is None) == (self.query is None):
            raise ValueError("Cần cung cấp đúng một trong ticker hoặc query.")
        return self


def yfinance_news(
    ticker: str | None = None,
    query: str | None = None,
    max_results: int = DEFAULT_MAX_RESULTS,
) -> str:
    """Gọi yfinance và trả JSON gọn để agent có thể dẫn nguồn."""
    lookup = {"ticker": ticker} if ticker is not None else {"query": query}
    source = {"source": "Yahoo Finance", **lookup}
    try:
        if ticker is not None:
            news = yf.Ticker(ticker).get_news(count=max_results)
        else:
            news = yf.Search(
                query,
                max_results=1,
                news_count=max_results,
                lists_count=0,
                timeout=call_timeout("tool"),
            ).news
        payload = compact_yahoo_news_payload(
            news, lookup=source, max_results=max_results
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("yfinance_news failed (%s)", type(exc).__name__)
        payload = {
            **source,
            "results": [],
            "error": "Yahoo Finance không thể hoàn thành yêu cầu lấy tin.",
            "code": "tool_provider_error",
        }
    return json.dumps(payload, ensure_ascii=False)


def get_yfinance_news_tool() -> StructuredTool:
    return StructuredTool.from_function(
        name="yfinance_news",
        description=YFINANCE_NEWS,
        func=yfinance_news,
        args_schema=NewsInput,
    )
