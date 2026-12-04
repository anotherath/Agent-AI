"""State dùng chung của graph + schema quyết định.

Mỗi node đọc/ghi một phần AgentState; LangGraph merge lại giữa các bước.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field
from typing_extensions import TypedDict

from agent.config import DEFAULT_MAX_REVIEW_LOOPS, get_max_review_loops


class PlanStep(BaseModel):
    """Một bước trong plan với tham số literal hoặc tham chiếu `$stepN.path`."""

    tool_name: str = ""
    tool_args: dict[str, Any] = Field(default_factory=dict)
    purpose: str = ""


class RouteDecision(BaseModel):
    """Chọn bước tiếp theo trước khi lập kế hoạch."""

    next: Literal["generate", "plan"]
    reason: str = Field(min_length=1)


class ReviewDecision(BaseModel):
    """Chọn trả lời hoặc lập plan bổ sung dựa trên dữ liệu đã có."""

    next: Literal["generate", "plan"]
    reason: str = Field(min_length=1)


class ToolPick(BaseModel):
    """Tên tool và args khi sửa một bước của plan."""

    tool_name: str = ""
    tool_args: dict[str, Any] = Field(default_factory=dict)
    reason: str = ""


class ToolResult(TypedDict, total=False):
    """Kết quả của một bước hoặc một lần thử tool."""

    step: int
    tool: str
    args: dict[str, Any]
    result: Any
    ok: bool
    code: str
    skipped: bool
    execution_failed: bool


# --- State graph ---


class AgentState(TypedDict, total=False):
    """Túi dữ liệu xuyên suốt graph."""

    # Input
    query: str
    user_id: str
    messages: list
    model: str | None  # catalog id provider:name; None → default catalog

    # Quyết định
    route: RouteDecision
    plan_reason: str
    review: ReviewDecision | None
    plan: list[PlanStep]
    step_index: int

    # RAG (chưa dùng trong graph hiện tại)
    documents_candidates: list
    documents: list
    retrieve_k: int
    rerank_top_n: int

    # Tools
    tool_results: list[ToolResult]
    tool_attempts: list[ToolResult]
    failed_tool: ToolResult | None
    tool_reselect_count: int
    execution_status: Literal["success", "retry", "failed"]

    # Budget
    review_count: int
    max_review_loops: int

    # Output
    answer: str


def initial_state(
    query: str,
    *,
    user_id: str = "",
    messages: list | None = None,
    model: str | None = None,
    max_review_loops: int | None = None,
) -> AgentState:
    """State mặc định trước START.

    model: catalog id (`provider:name`); None → default trong llm_providers.
    max_review_loops: None → đọc MAX_REVIEW_LOOPS từ env.
    """
    return {
        "query": query,
        "user_id": user_id,
        "messages": messages or [],
        "model": (model or "").strip() or None,
        "plan_reason": "",
        "review": None,
        "plan": [],
        "step_index": 0,
        "documents_candidates": [],
        "documents": [],
        "retrieve_k": 20,
        "rerank_top_n": 5,
        "tool_results": [],
        "tool_reselect_count": 0,
        "tool_attempts": [],
        "failed_tool": None,
        "execution_status": "success",
        "review_count": 0,
        "max_review_loops": (
            get_max_review_loops() if max_review_loops is None else max_review_loops
        ),
        "answer": "",
    }


__all__ = [
    "AgentState",
    "PlanStep",
    "RouteDecision",
    "ReviewDecision",
    "ToolPick",
    "ToolResult",
    "DEFAULT_MAX_REVIEW_LOOPS",
    "initial_state",
]
