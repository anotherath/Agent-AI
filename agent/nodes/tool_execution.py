"""Node tool_execution — gọi đúng 1 tool từ tool_pick (sau tool_select)."""

from __future__ import annotations

from typing import Any

from agent.config import get_tool_reselect_max_retries
from agent.nodes.util.tool_invocation import invoke_named_tool, tool_error_result
from agent.state import AgentState
from agent.tools.registry import (
    is_no_tool,
    known_tool_names_sorted,
    no_tool_result,
    resolve_tool_name,
)


def tool_execution_node(state: AgentState) -> dict[str, Any]:
    query = state.get("query") or ""
    tool_results = list(state.get("tool_results") or [])
    step = len(tool_results)
    pick = state.get("tool_pick")

    tool_name = pick.tool_name if pick is not None else None
    tool_args = pick.tool_args if pick is not None else None
    reselect_count = state.get("tool_reselect_count", 0)

    skip_tool = is_no_tool(tool_name)
    if skip_tool:
        reason = pick.reason.strip() if pick is not None else ""
        entry = no_tool_result(step=step, reason=reason)
    elif resolved := resolve_tool_name(tool_name):
        entry = invoke_named_tool(
            tool_name=resolved,
            tool_args=tool_args,
            query=query,
            tool_results=tool_results,
            step=step,
        )
    else:
        raw_name = (tool_name or "").strip() or "(invalid)"
        available = ", ".join(known_tool_names_sorted()) or "(none)"
        entry = tool_error_result(
            step=step,
            tool=raw_name,
            args=tool_args,
            code="unknown_tool",
            detail=f"Unknown tool: {raw_name}. Available tools: {available}",
        )

    tool_results.append(entry)
    updates = {
        "tool_results": tool_results,
        "step_index": step,
        "tool_reselect_count": 0,
    }
    if entry.get("ok") is False:
        if reselect_count < get_tool_reselect_max_retries():
            updates["tool_reselect_count"] = reselect_count + 1
        else:
            updates["after_tool_next"] = "generate"
    elif skip_tool and reselect_count:
        updates["after_tool_next"] = "generate"
    return updates


__all__ = ["tool_execution_node"]
