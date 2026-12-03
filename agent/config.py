"""Knob agent đọc từ env (.env). Sửa tại đây / .env, không hardcode trong node.

Env:
  MAX_REVIEW_LOOPS           mặc định 2
  OPENROUTER_DECISION_CONFIDENCE_THRESHOLD   mặc định 0.65
  OPENROUTER_DECISION_MODEL  ID model quyết định do backend chọn
  TOOL_SELECT_MAX_RETRIES    mặc định 1 (retry khi tool_select tên trống/không hợp lệ)
  TOOL_RESELECT_MAX_RETRIES  mặc định 1 (số lần chọn lại sau lỗi thực thi tool)
  PLANNER_MAX_RETRIES        mặc định 1 (số lần sửa cho mỗi bước lỗi)
"""

from __future__ import annotations

import os

from dotenv import load_dotenv

from agent.errors import (
    DecisionModelConfigurationError,
    InvalidDecisionConfidenceThresholdError,
)

load_dotenv()

DEFAULT_MAX_REVIEW_LOOPS = 2
DEFAULT_DECISION_CONFIDENCE_THRESHOLD = 0.65
DEFAULT_TOOL_SELECT_MAX_RETRIES = 1
DEFAULT_TOOL_RESELECT_MAX_RETRIES = 1
DEFAULT_PLANNER_MAX_RETRIES = 1


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ValueError(f"Invalid {name}={raw!r}; expected int.") from exc


def get_max_review_loops() -> int:
    return _env_int("MAX_REVIEW_LOOPS", DEFAULT_MAX_REVIEW_LOOPS)


def get_decision_confidence_threshold(override: float | None = None) -> float:
    """Đọc ngưỡng hữu hạn từ 0 đến 1 cho lượt chạy."""
    if override is None:
        raw = os.getenv("OPENROUTER_DECISION_CONFIDENCE_THRESHOLD", "").strip()
        try:
            threshold = float(raw) if raw else DEFAULT_DECISION_CONFIDENCE_THRESHOLD
        except ValueError as exc:
            raise InvalidDecisionConfidenceThresholdError() from exc
    else:
        threshold = override

    if not 0 <= threshold <= 1:
        raise InvalidDecisionConfidenceThresholdError()
    return threshold


def get_openrouter_decision_model() -> str:
    model = os.getenv("OPENROUTER_DECISION_MODEL", "").strip()
    if not model:
        raise DecisionModelConfigurationError()
    return model


def get_tool_select_max_retries() -> int:
    """Số lần retry sau lần chọn tool đầu (tên trống hoặc không hợp lệ). Tối thiểu 0."""
    return max(0, _env_int("TOOL_SELECT_MAX_RETRIES", DEFAULT_TOOL_SELECT_MAX_RETRIES))


def get_tool_reselect_max_retries() -> int:
    """Số lần chọn lại sau lỗi thực thi trong nhánh một tool."""
    return max(
        0, _env_int("TOOL_RESELECT_MAX_RETRIES", DEFAULT_TOOL_RESELECT_MAX_RETRIES)
    )


def get_planner_max_retries() -> int:
    """Số lần sửa mỗi bước lỗi (tên/args/$stepN) trong plan_execution. Tối thiểu 0."""
    return max(0, _env_int("PLANNER_MAX_RETRIES", DEFAULT_PLANNER_MAX_RETRIES))


__all__ = [
    "DEFAULT_MAX_REVIEW_LOOPS",
    "DEFAULT_DECISION_CONFIDENCE_THRESHOLD",
    "DEFAULT_TOOL_SELECT_MAX_RETRIES",
    "DEFAULT_TOOL_RESELECT_MAX_RETRIES",
    "DEFAULT_PLANNER_MAX_RETRIES",
    "get_max_review_loops",
    "get_decision_confidence_threshold",
    "get_openrouter_decision_model",
    "get_tool_select_max_retries",
    "get_tool_reselect_max_retries",
    "get_planner_max_retries",
]
