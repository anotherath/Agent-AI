"""State dùng chung của graph + schema quyết định.

Mỗi node đọc/ghi một phần AgentState; LangGraph merge lại giữa các bước.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field
from typing_extensions import TypedDict

from agent.config import (
    DEFAULT_DECISION_CONFIDENCE_THRESHOLD,
    DEFAULT_MAX_REVIEW_LOOPS,
    get_decision_confidence_threshold,
    get_max_review_loops,
)

# --- Literals ---

RouteKind = Literal["direct", "single_tool", "multi_plan"]
ReviewNext = Literal["generate", "single_tool", "multi_plan"]
DecidedBy = Literal["decisions", "llm", "context"]
AfterToolNext = Literal["generate", "gather_review"]


# --- Schema quyết định / plan / tool ---


class PlanStep(BaseModel):
    """Một bước trong plan với tham số literal hoặc tham chiếu `$stepN.path`."""

    tool_name: str
    tool_args: dict[str, Any] = Field(default_factory=dict)
    purpose: str = ""


class RouteDecision(BaseModel):
    """Output orchestrator → chỉ chọn nhánh (không chọn tool/plan)."""

    route: RouteKind
    reason: str = ""
    tool_name: str | None = None
    tool_args: dict[str, Any] | None = None
    confidence: float | None = None  # từ Decisions API; LLM → null
    decided_by: DecidedBy = "llm"


class ReviewDecision(BaseModel):
    """Output gather_review → bước tiếp theo sau execute."""

    next: ReviewNext
    tool_name: str | None = None
    tool_args: dict[str, Any] | None = None
    reason: str = ""
    confidence: float | None = None
    decided_by: DecidedBy = "llm"


class ToolPick(BaseModel):
    """Output node tool_select → tên tool + args để tool_execution gọi."""

    tool_name: str = ""
    tool_args: dict[str, Any] = Field(default_factory=dict)
    reason: str = ""


class ToolResult(TypedDict, total=False):
    """Một lần gọi tool (append vào tool_results)."""

    step: int
    tool: str
    args: dict[str, Any]
    result: Any
    ok: bool
    code: str
    skipped: bool


# --- State graph ---


class AgentState(TypedDict, total=False):
    """Túi dữ liệu xuyên suốt graph."""

    # Input
    query: str
    user_id: str
    messages: list
    model: str | None  # catalog id provider:name; None → default catalog

    # Quyết định
    route: RouteDecision | None
    review: ReviewDecision | None
    plan: list[PlanStep]
    step_index: int

    # RAG (chưa dùng trong graph hiện tại)
    documents_candidates: list
    documents: list
    retrieve_k: int
    rerank_top_n: int

    # Tools
    tool_pick: ToolPick | None  # tool_select → tool_execution
    tool_results: list[ToolResult]
    tool_reselect_count: int  # số lần chọn lại của tool đang xử lý
    after_tool_next: AfterToolNext  # tool_execution xong → generate | gather_review

    # Budget / threshold
    review_count: int
    max_review_loops: int
    decision_confidence_threshold: float

    # Output
    answer: str


def initial_state(
    query: str,
    *,
    user_id: str = "",
    messages: list | None = None,
    model: str | None = None,
    max_review_loops: int | None = None,
    decision_confidence_threshold: float | None = None,
) -> AgentState:
    """State mặc định trước START.

    model: catalog id (`provider:name`); None → default trong llm_providers.
    max_review_loops / decision_confidence_threshold: None → đọc từ env
    (MAX_REVIEW_LOOPS, OPENROUTER_DECISION_CONFIDENCE_THRESHOLD).
    """
    return {
        "query": query,
        "user_id": user_id,
        "messages": messages or [],
        "model": (model or "").strip() or None,
        "route": None,
        "review": None,
        "plan": [],
        "step_index": 0,
        "documents_candidates": [],
        "documents": [],
        "retrieve_k": 20,
        "rerank_top_n": 5,
        "tool_pick": None,
        "tool_results": [],
        "tool_reselect_count": 0,
        "after_tool_next": "generate",
        "review_count": 0,
        "max_review_loops": (
            get_max_review_loops() if max_review_loops is None else max_review_loops
        ),
        "decision_confidence_threshold": get_decision_confidence_threshold(
            decision_confidence_threshold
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
    "RouteKind",
    "ReviewNext",
    "DecidedBy",
    "AfterToolNext",
    "DEFAULT_MAX_REVIEW_LOOPS",
    "DEFAULT_DECISION_CONFIDENCE_THRESHOLD",
    "initial_state",
]
