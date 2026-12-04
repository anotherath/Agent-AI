"""Các tool tra cứu dữ liệu tài chính."""

from langchain_core.tools import BaseTool

from agent.tools.finance.yfinance_news import get_yfinance_news_tool


def get_finance_tools() -> list[BaseTool]:
    return [get_yfinance_news_tool()]


__all__ = ["get_finance_tools"]
