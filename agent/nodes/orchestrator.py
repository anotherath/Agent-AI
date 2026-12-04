"""Node chọn plan hoặc generate bằng Decider, có model chat dự phòng."""

import logging

from agent.config import (
    get_decision_confidence_threshold,
    get_openrouter_decision_model,
)
from agent.models import get_chat_model
from agent.nodes.util.decisions_client import classify_choice
from agent.nodes.util.prompt_context import recent_history
from agent.nodes.util.structured_output import invoke_structured
from agent.prompts.orchestrator import (
    ORCHESTRATOR_CRITERIA,
    ORCHESTRATOR_SYSTEM,
    ORCHESTRATOR_USER,
)
from agent.state import AgentState, RouteDecision
from agent.tools.registry import tool_catalog_text
from agent.turn_context import turn_context_hint

logger = logging.getLogger(__name__)


def orchestrator_node(state: AgentState) -> dict[str, RouteDecision]:
    query = state.get("query") or ""
    history = recent_history(state.get("messages"))
    system = ORCHESTRATOR_SYSTEM.format(tool_catalog=tool_catalog_text())
    turn_hint = turn_context_hint()
    choice = classify_choice(
        model=get_openrouter_decision_model(),
        state={"query": query, "messages": history, "turn_context": turn_hint},
        question_id="route",
        instructions=system,
        criteria=ORCHESTRATOR_CRITERIA,
    )
    if choice is not None and choice.confidence > get_decision_confidence_threshold():
        logger.info(
            "Agent route via Decisions: %s (%.3f)", choice.choice, choice.confidence
        )
        return {
            "route": RouteDecision.model_validate(
                {"next": choice.choice, "reason": "OpenRouter Decisions"}
            )
        }

    logger.info("Agent route via chat model fallback")
    model = get_chat_model().with_structured_output(RouteDecision)
    chat = [
        {"role": "system", "content": system + turn_hint},
        *history,
        {"role": "user", "content": ORCHESTRATOR_USER.format(query=query)},
    ]
    return {"route": invoke_structured(model, chat, RouteDecision.model_validate)}
