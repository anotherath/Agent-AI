"""Knob agent đọc từ env (.env). Sửa tại đây / .env, không hardcode trong node.

Env:
  MAX_REVIEW_LOOPS           mặc định 2
  TOOL_RESELECT_MAX_RETRIES  mặc định 1 (số lần chọn lại sau lỗi thực thi tool)
  PLANNER_MAX_RETRIES        mặc định 1 (số lần sửa cho mỗi bước lỗi)
  OPENROUTER_DECISION_MODEL  mặc định perplexity/pplx-decider-v1.3:free
  OPENROUTER_DECISION_CONFIDENCE_THRESHOLD  mặc định 0.80
  OPENROUTER_DECISION_TIMEOUT  mặc định 5 giây
"""

from __future__ import annotations

import os

from dotenv import load_dotenv

load_dotenv()

DEFAULT_MAX_REVIEW_LOOPS = 2
DEFAULT_TOOL_RESELECT_MAX_RETRIES = 1
DEFAULT_PLANNER_MAX_RETRIES = 1
DEFAULT_DECISION_MODEL = "perplexity/pplx-decider-v1.3:free"
DEFAULT_DECISION_CONFIDENCE_THRESHOLD = 0.80
DEFAULT_DECISION_TIMEOUT = 5


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ValueError(f"Invalid {name}={raw!r}; expected int.") from exc


def get_max_review_loops() -> int:
    return max(0, _env_int("MAX_REVIEW_LOOPS", DEFAULT_MAX_REVIEW_LOOPS))


def get_openrouter_decision_model() -> str:
    return os.getenv("OPENROUTER_DECISION_MODEL", "").strip() or DEFAULT_DECISION_MODEL


def get_decision_timeout() -> int:
    return max(1, _env_int("OPENROUTER_DECISION_TIMEOUT", DEFAULT_DECISION_TIMEOUT))


def get_decision_confidence_threshold() -> float:
    name = "OPENROUTER_DECISION_CONFIDENCE_THRESHOLD"
    raw = os.getenv(name, "").strip()
    threshold = float(raw) if raw else DEFAULT_DECISION_CONFIDENCE_THRESHOLD
    if not 0 <= threshold <= 1:
        raise ValueError(f"{name} must be between 0 and 1")
    return threshold


def get_tool_reselect_max_retries() -> int:
    """Số lần chọn lại sau lỗi thực thi cho mỗi bước."""
    return max(
        0, _env_int("TOOL_RESELECT_MAX_RETRIES", DEFAULT_TOOL_RESELECT_MAX_RETRIES)
    )


def get_planner_max_retries() -> int:
    """Số lần sửa mỗi bước lỗi (tên/args/$stepN) trong plan_execution. Tối thiểu 0."""
    return max(0, _env_int("PLANNER_MAX_RETRIES", DEFAULT_PLANNER_MAX_RETRIES))


__all__ = [
    "DEFAULT_MAX_REVIEW_LOOPS",
    "DEFAULT_TOOL_RESELECT_MAX_RETRIES",
    "DEFAULT_PLANNER_MAX_RETRIES",
    "get_max_review_loops",
    "get_openrouter_decision_model",
    "get_decision_confidence_threshold",
    "get_decision_timeout",
    "get_tool_reselect_max_retries",
    "get_planner_max_retries",
]
