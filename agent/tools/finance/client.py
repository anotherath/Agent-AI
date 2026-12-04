"""Chuẩn hóa dữ liệu Yahoo Finance cho nhóm tool tài chính."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any, NotRequired, TypedDict
from urllib.parse import urlsplit

# Giữ nguyên URL và JSON trong giới hạn evidence của một kết quả tool.
_RESULT_BYTES = 1900
_SUMMARY_CHARS = 180


class NewsArticle(TypedDict):
    title: str
    url: str
    publisher: str | None
    published_at: str | None
    summary: NotRequired[str]


def _text(value: Any) -> str:
    return " ".join(value.split()) if isinstance(value, str) else ""


def _http_url(value: Any) -> str:
    if isinstance(value, dict):
        value = value.get("url")
    if not isinstance(value, str):
        return ""
    value = value.strip()
    try:
        parsed = urlsplit(value)
        return value if parsed.scheme in ("http", "https") and parsed.hostname else ""
    except ValueError:
        return ""


def _published_at(value: Any) -> str | None:
    try:
        if type(value) is int:
            instant = datetime.fromtimestamp(value, tz=UTC)
        elif isinstance(value, str):
            instant = datetime.fromisoformat(value)
        else:
            return None
        return (
            instant.astimezone(UTC).isoformat() if instant.tzinfo is not None else None
        )
    except (ValueError, OverflowError, OSError):
        return None


def _article(raw: Any) -> NewsArticle | None:
    if not isinstance(raw, dict):
        return None
    content = raw.get("content")
    if isinstance(content, dict):
        title = _text(content.get("title"))
        url = _http_url(content.get("canonicalUrl")) or _http_url(
            content.get("clickThroughUrl")
        )
        provider = content.get("provider")
        publisher = (
            _text(provider.get("displayName")) if isinstance(provider, dict) else ""
        )
        published = _published_at(content.get("pubDate"))
        summary = _text(content.get("summary")) or _text(content.get("description"))
    else:
        title = _text(raw.get("title"))
        url = _http_url(raw.get("link"))
        publisher = _text(raw.get("publisher"))
        published = _published_at(raw.get("providerPublishTime"))
        summary = _text(raw.get("summary"))
    if not title or not url:
        return None
    article: NewsArticle = {
        "title": title,
        "url": url,
        "publisher": publisher or None,
        "published_at": published,
    }
    if summary:
        article["summary"] = summary[:_SUMMARY_CHARS]
    return article


def compact_yahoo_news_payload(
    news: object,
    *,
    lookup: dict[str, str | None],
    max_results: int,
) -> dict[str, Any]:
    """Giữ các bài có tiêu đề và URL hợp lệ theo thứ tự Yahoo trả về."""
    if not isinstance(news, list):
        raise TypeError("Invalid Yahoo Finance news payload")
    results: list[NewsArticle] = []
    payload = {**lookup, "results": results}
    seen: set[str] = set()
    for raw in news:
        article = _article(raw)
        if article is None or article["url"] in seen:
            continue
        results.append(article)
        if len(json.dumps(payload, ensure_ascii=False).encode()) > _RESULT_BYTES:
            results.pop()
            continue
        seen.add(article["url"])
        if len(results) == max_results:
            break
    return payload
