"""Node tool_select — chọn đúng 1 tool + args, ghi tool_pick vào state."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ValidationError

from agent.nodes.util.prompt_context import recent_history
from agent.nodes.util.run_budget import BudgetExhausted
from agent.nodes.util.tool_pick import pick_single_tool
from agent.state import AgentState, ToolPick
from agent.tools.registry import (
    NO_TOOL_NAME,
    get_tool,
    is_no_tool,
    resolve_tool_name,
    resolve_tool_select_name,
)


def tool_select_node(state: AgentState) -> dict[str, Any]:
    """Chọn tool cho nhánh single_tool; ghi tool_pick vào state."""
    if state.get("route") and state["route"].decided_by == "context":
        return {"tool_pick": state["tool_pick"]}
    query = state.get("query") or ""
    review = state.get("review")

    route = state.get("route")
    if review is None and route and route.route == "single_tool":
        candidate = resolve_tool_name(route.tool_name)
        if candidate and route.tool_args is not None:
            schema = get_tool(candidate).args_schema
            try:
                if isinstance(schema, type) and issubclass(schema, BaseModel):
                    schema.model_validate(route.tool_args)
            except ValidationError:
                pass
            else:
                return {
                    "tool_pick": ToolPick(
                        tool_name=candidate,
                        tool_args=route.tool_args,
                        reason=route.reason,
                    )
                }

    tool_name: str | None = None
    tool_args: dict[str, Any] | None = None
    reason = ""
    if review is not None and getattr(review, "next", None) == "single_tool":
        tool_name = review.tool_name
        tool_args = review.tool_args
        reason = review.reason or "from_review"

    resolved = resolve_tool_select_name(tool_name)
    if resolved is not None:
        if is_no_tool(resolved):
            return {
                "tool_pick": ToolPick(
                    tool_name=NO_TOOL_NAME,
                    tool_args={},
                    reason=reason or "no_tool",
                )
            }
        return {
            "tool_pick": ToolPick(
                tool_name=resolved,
                tool_args=tool_args or {},
                reason=reason or "from_review",
            )
        }

    try:
        picked = pick_single_tool(query, recent_history(state.get("messages")))
    except BudgetExhausted:
        if not state.get("tool_results"):
            raise
        picked = ToolPick(tool_name=NO_TOOL_NAME, reason="run_budget_exhausted")
    return {"tool_pick": picked}


__all__ = ["tool_select_node"]
