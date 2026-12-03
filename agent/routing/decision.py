"""Định tuyến và đánh giá kết quả bằng model do backend cấu hình."""

from __future__ import annotations

from typing import Any

from agent.config import get_openrouter_decision_model
from agent.nodes.util.prompt_context import evidence, recent_history
from agent.prompts.gather_review import (
    GATHER_REVIEW_CRITERIA,
    GATHER_REVIEW_INSTRUCTIONS,
)
from agent.prompts.orchestrator import (
    ORCHESTRATOR_CRITERIA,
    ORCHESTRATOR_INSTRUCTIONS,
)
from agent.routing.decisions_client import classify_choice
from agent.routing.llm_fallback import llm_review, llm_route
from agent.state import (
    DEFAULT_DECISION_CONFIDENCE_THRESHOLD,
    ReviewDecision,
    ReviewNext,
    RouteDecision,
    RouteKind,
)
from agent.turn_context import turn_context_hint

_ROUTE_OPTIONS = frozenset(ORCHESTRATOR_CRITERIA)
_REVIEW_OPTIONS = frozenset(GATHER_REVIEW_CRITERIA)


def decide_route(
    *,
    query: str,
    tool_catalog: str,
    messages: list | None = None,
    threshold: float = DEFAULT_DECISION_CONFIDENCE_THRESHOLD,
) -> RouteDecision:
    state: dict[str, Any] = {"query": query}
    if messages:
        state["messages"] = recent_history(messages)

    choice = classify_choice(
        model=get_openrouter_decision_model(),
        state=state,
        question_id="route",
        instructions=ORCHESTRATOR_INSTRUCTIONS.format(tool_catalog=tool_catalog)
        + turn_context_hint(),
        criteria=ORCHESTRATOR_CRITERIA,
    )
    if (
        choice is not None
        and choice.confidence >= threshold
        and choice.choice in _ROUTE_OPTIONS
    ):
        return RouteDecision(
            route=coerce_route(choice.choice),
            reason="openrouter_decisions",
            confidence=choice.confidence,
            decided_by="decisions",
        )

    return llm_route(query=query, tool_catalog=tool_catalog, messages=messages)


def decide_review(
    *,
    query: str,
    tool_results: list,
    tool_catalog: str,
    threshold: float = DEFAULT_DECISION_CONFIDENCE_THRESHOLD,
) -> ReviewDecision:
    state = {
        "query": query,
        "tool_results": evidence(tool_results),
    }
    choice = classify_choice(
        model=get_openrouter_decision_model(),
        state=state,
        question_id="review",
        instructions=GATHER_REVIEW_INSTRUCTIONS.format(tool_catalog=tool_catalog)
        + turn_context_hint(),
        criteria=GATHER_REVIEW_CRITERIA,
    )
    if (
        choice is not None
        and choice.confidence >= threshold
        and choice.choice in _REVIEW_OPTIONS
    ):
        return ReviewDecision(
            next=coerce_review_next(choice.choice),
            reason="openrouter_decisions",
            confidence=choice.confidence,
            decided_by="decisions",
        )

    return llm_review(
        query=query,
        tool_results=tool_results,
        tool_catalog=tool_catalog,
    )


def coerce_route(value: str) -> RouteKind:
    if value not in _ROUTE_OPTIONS:
        raise ValueError(f"Invalid route: {value}")
    return value  # type: ignore[return-value]


def coerce_review_next(value: str) -> ReviewNext:
    if value not in _REVIEW_OPTIONS:
        raise ValueError(f"Invalid review next: {value}")
    return value  # type: ignore[return-value]


__all__ = ["decide_route", "decide_review", "coerce_route", "coerce_review_next"]
