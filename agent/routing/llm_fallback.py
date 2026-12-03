"""LLM dự phòng với structured output cho route và review."""

from __future__ import annotations

from typing import Any

from langchain_openai import ChatOpenAI

from agent.errors import ModelOutputError
from agent.llm_providers import default_model_id, is_model_available, list_public_models
from agent.models import get_chat_model
from agent.nodes.util.prompt_context import evidence, recent_history
from agent.nodes.util.structured_output import invoke_structured
from agent.prompts.gather_review import (
    GATHER_REVIEW_LLM_SYSTEM,
    GATHER_REVIEW_LLM_USER,
)
from agent.prompts.orchestrator import ORCHESTRATOR_LLM_SYSTEM
from agent.state import ReviewDecision, RouteDecision
from agent.tools.registry import sanitize_review_decision
from agent.turn_context import turn_context_hint


def _fallback_chat_model() -> ChatOpenAI:
    default = default_model_id()
    available = [
        entry for entry in list_public_models() if is_model_available(entry.id)
    ]
    model = next(
        (entry.id for entry in available if entry.provider == "openrouter"), None
    )
    if model is None:
        model = (
            default
            if is_model_available(default)
            else next((entry.id for entry in available), default)
        )
    return get_chat_model(model=model)


def _coerce_route(result: Any) -> RouteDecision:
    if isinstance(result, RouteDecision):
        decision = result
    elif result is None:
        raise ValueError("structured_output_none")
    else:
        decision = RouteDecision.model_validate(result)
    decision.decided_by = "llm"
    decision.confidence = None
    return decision


def _coerce_review(result: Any) -> ReviewDecision:
    if isinstance(result, ReviewDecision):
        decision = result
    elif result is None:
        raise ValueError("structured_output_none")
    else:
        decision = ReviewDecision.model_validate(result)
    decision.decided_by = "llm"
    decision.confidence = None
    return sanitize_review_decision(decision)


def llm_route(
    *,
    query: str,
    tool_catalog: str,
    messages: list | None = None,
) -> RouteDecision:
    llm = _fallback_chat_model().with_structured_output(RouteDecision)
    system = (
        ORCHESTRATOR_LLM_SYSTEM.format(tool_catalog=tool_catalog) + turn_context_hint()
    )
    human = f"Query: {query}"
    if messages:
        human += f"\nMessages: {recent_history(messages)!r}"
    chat = [
        {"role": "system", "content": system},
        {"role": "user", "content": human},
    ]
    try:
        return invoke_structured(llm, chat, _coerce_route)
    except ModelOutputError:
        chat.append(
            {
                "role": "user",
                "content": "Trả RouteDecision hợp lệ với route và reason.",
            }
        )
    try:
        return invoke_structured(llm, chat, _coerce_route)
    except ModelOutputError:
        return RouteDecision(
            route="multi_plan",
            reason="structured_output_none: fallback multi_plan",
            decided_by="llm",
            confidence=None,
        )


def llm_review(
    *,
    query: str,
    tool_results: list,
    tool_catalog: str,
) -> ReviewDecision:
    llm = _fallback_chat_model().with_structured_output(ReviewDecision)
    system = (
        GATHER_REVIEW_LLM_SYSTEM.format(tool_catalog=tool_catalog) + turn_context_hint()
    )
    user = GATHER_REVIEW_LLM_USER.format(
        query=query,
        tool_results=evidence(tool_results),
    )
    chat = [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]
    try:
        return invoke_structured(llm, chat, _coerce_review)
    except ModelOutputError:
        chat.append(
            {
                "role": "user",
                "content": "Trả ReviewDecision hợp lệ với next và reason.",
            }
        )
    try:
        return invoke_structured(llm, chat, _coerce_review)
    except ModelOutputError:
        return ReviewDecision(
            next="generate",
            reason="structured_output_none: fallback generate",
            decided_by="llm",
            confidence=None,
        )


__all__ = ["llm_route", "llm_review"]
