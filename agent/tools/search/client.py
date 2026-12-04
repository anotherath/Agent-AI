"""Chuẩn hóa kết quả tìm kiếm và trích xuất web."""

from __future__ import annotations

import json
import logging
import os
import re
from typing import Any

from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)

# Giới hạn từng kết quả trước khi đưa vào context của agent.
_SEARCH_CONTENT_CHARS = 350
_SEARCH_RESULT_BYTES = 1900
DEFAULT_EXTRACT_CONTENT_CHARS = 6000

_MD_IMAGE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_MD_LINK_JS = re.compile(r"\[([^\]]*)\]\(\s*javascript:[^)]*\)", re.IGNORECASE)
_HTML_TAG = re.compile(r"<[^>]+>")
_MULTI_NL = re.compile(r"\n{3,}")
_BARE_MEDIA_URL = re.compile(
    r"https?://\S+\.(?:png|jpe?g|gif|svg|webp|ico)(?:\?\S*)?",
    re.IGNORECASE,
)


def tavily_api_key() -> str:
    return os.getenv("TAVILY_API_KEY", "").strip()


def require_api_key() -> str:
    key = tavily_api_key()
    if not key:
        raise ValueError(
            "Missing TAVILY_API_KEY. Set it in the environment or .env file."
        )
    return key


def tavily_failure(tool: str, error: Exception) -> dict[str, Any]:
    logger.warning("%s failed (%s)", tool, type(error).__name__)
    return {
        "error": "Dịch vụ Tavily không thể hoàn thành yêu cầu.",
        "code": "tool_provider_error",
    }


def _normalize(text: str) -> str:
    return " ".join(text.split()).strip()


def _clip(text: str, limit: int) -> str:
    text = _normalize(text)
    if len(text) <= limit:
        return text
    return text[:limit].rstrip() + "…"


def clean_extract_text(text: str) -> str:
    """Bỏ chrome trang (ảnh markdown, JS link, HTML) — giữ text đọc được."""
    if not text:
        return ""
    cleaned = text.replace("\r\n", "\n").replace("\r", "\n")
    cleaned = _MD_IMAGE.sub("", cleaned)
    cleaned = _MD_LINK_JS.sub(r"\1", cleaned)
    cleaned = _HTML_TAG.sub(" ", cleaned)
    cleaned = _BARE_MEDIA_URL.sub("", cleaned)

    lines: list[str] = []
    for line in cleaned.split("\n"):
        s = line.strip()
        if not s:
            if lines and lines[-1] != "":
                lines.append("")
            continue
        # Bỏ dòng chỉ còn markdown link ảnh / URL media
        if s.startswith("![") or s.startswith("]("):
            continue
        low = s.lower()
        if low in {"đăng nhập", "login", "sign in", "đăng ký", "register"}:
            continue
        if low.startswith("chia sẻ") or low.startswith("share "):
            continue
        lines.append(s)

    cleaned = "\n".join(lines)
    cleaned = _MULTI_NL.sub("\n\n", cleaned)
    return cleaned.strip()


def compact_tavily_extract_payload(
    *,
    url: str,
    title: str | None,
    content: str,
    extract_depth: str,
    format: str,
    content_chars: int = DEFAULT_EXTRACT_CONTENT_CHARS,
) -> dict[str, Any]:
    """Payload gọn cho agent: url/title/content sạch, không dump results thô."""
    cleaned = clean_extract_text(content)
    # Clip theo ký tự (giữ newline đã clean; không flatten hết như search snippet).
    if len(cleaned) > content_chars:
        cleaned = cleaned[:content_chars].rstrip() + "…"
    payload: dict[str, Any] = {
        "url": url,
        "extract_depth": extract_depth,
        "format": format,
        "content": cleaned,
    }
    if title and str(title).strip():
        payload["title"] = str(title).strip()
    return payload


def compact_ddgs_search_payload(
    *,
    query: str,
    results: list[Any],
    max_results: int,
) -> dict[str, Any]:
    """Giữ tiêu đề và URL nguyên vẹn trong ngân sách evidence của agent."""
    compact_results: list[dict[str, str]] = []
    payload = {"query": query, "results": compact_results}
    seen: set[str] = set()
    for item in results:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()
        url = str(item.get("href") or "").strip()
        if not title or not url.startswith(("http://", "https://")) or url in seen:
            continue
        content = _clip(str(item.get("body") or ""), _SEARCH_CONTENT_CHARS)
        compact_results.append({"title": title, "url": url, "content": content})
        if len(to_tool_result(payload).encode()) > _SEARCH_RESULT_BYTES:
            compact_results.pop()
            continue
        seen.add(url)
        if len(compact_results) == max_results:
            break
    return payload


def to_tool_result(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False, default=str)
