"""Node orchestrator: OpenRouter Decisions → RouteDecision."""

from __future__ import annotations

from typing import Any

from agent.nodes.util.context_routing import context_route
from agent.routing import decide_route
from agent.state import (
    DEFAULT_DECISION_CONFIDENCE_THRESHOLD,
    AgentState,
)
from agent.tools.registry import tool_catalog_text


def orchestrator_node(state: AgentState) -> dict[str, Any]:
    query = state.get("query") or ""
    contextual = context_route(query)
    if contextual is not None:
        return {**contextual, "review": None, "after_tool_next": "generate"}
    threshold = float(
        state.get(
            "decision_confidence_threshold", DEFAULT_DECISION_CONFIDENCE_THRESHOLD
        )
    )
    route = decide_route(
        query=query,
        tool_catalog=tool_catalog_text(),
        messages=state.get("messages"),
        threshold=threshold,
    )
    after_tool_next = "generate"
    return {
        "route": route,
        "review": None,
        "after_tool_next": after_tool_next,
    }
