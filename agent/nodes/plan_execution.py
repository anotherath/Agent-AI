"""Node plan_execution — chạy plan tuần tự + resolve $stepN + rematch từng bước."""

from __future__ import annotations

from typing import Any

from agent.config import get_planner_max_retries, get_tool_reselect_max_retries
from agent.nodes.util.arg_resolution import FailedStepError, StepReferenceError
from agent.nodes.util.run_budget import plan_limit
from agent.nodes.util.step_rematch import (
    precheck_step_args,
    rematch_step_args,
    rematch_step_pick,
)
from agent.nodes.util.tool_invocation import invoke_named_tool, tool_error_result
from agent.nodes.util.tool_pick import pick_single_tool
from agent.state import AgentState, PlanStep, ToolResult
from agent.tools.registry import known_tool_names_sorted, resolve_tool_name


def _soft_fail(
    *,
    step: PlanStep,
    step_idx: int,
    tool_label: str,
    tool_args: dict[str, Any] | None,
    error: str,
    code: str,
) -> ToolResult:
    return tool_error_result(
        step=step_idx,
        tool=tool_label,
        args=tool_args,
        detail=error,
        code=code,
        skipped=code == "tool_dependency_failed",
        purpose=step.purpose,
    )


def _run_step_with_rematch(
    *,
    query: str,
    step: PlanStep,
    step_idx: int,
    tool_results: list,
    messages: list | None,
    max_retries: int,
) -> ToolResult:
    """Chạy một bước; mỗi lỗi args/tên được sửa tối đa max_retries lần."""
    tool_name = resolve_tool_name(step.tool_name)
    tool_args: dict[str, Any] | None = dict(step.tool_args or {})
    name_retries = 0
    args_retries = 0

    while True:
        if tool_name is None:
            if name_retries >= max_retries:
                available = ", ".join(known_tool_names_sorted()) or "(none)"
                raw = (step.tool_name or "").strip() or "(invalid)"
                return _soft_fail(
                    step=step,
                    step_idx=step_idx,
                    tool_label=raw,
                    tool_args=tool_args,
                    error=(f"Unknown tool: {raw}. Available tools: {available}"),
                    code="unknown_tool",
                )
            tool_name, tool_args = rematch_step_pick(
                query=query,
                step=step,
                messages=messages,
                pick_single_tool=pick_single_tool,
            )
            name_retries += 1
            continue

        pre_code = "invalid_tool_args"
        try:
            pre_err = precheck_step_args(
                tool_name=tool_name,
                tool_args=tool_args,
                tool_results=tool_results,
            )
        except FailedStepError as exc:
            return _soft_fail(
                step=step,
                step_idx=step_idx,
                tool_label=tool_name,
                tool_args=tool_args,
                error=exc.args[0],
                code="tool_dependency_failed",
            )
        except StepReferenceError as exc:
            pre_err = exc.args[0]
            pre_code = "tool_dependency_failed"
        if pre_err:
            if args_retries >= max_retries:
                return _soft_fail(
                    step=step,
                    step_idx=step_idx,
                    tool_label=tool_name,
                    tool_args=tool_args,
                    error=pre_err,
                    code=pre_code,
                )
            tool_args = rematch_step_args(
                query=query,
                step=step,
                tool_name=tool_name,
                previous_args=tool_args,
                tool_results=tool_results,
                error=pre_err,
            )
            args_retries += 1
            continue

        entry = invoke_named_tool(
            tool_name=tool_name,
            tool_args=tool_args,
            query=query,
            tool_results=tool_results,
            step=step_idx,
        )
        if entry.get("ok"):
            return entry

        raw = entry.get("result")
        if entry.get("code") == "invalid_tool_args" and args_retries < max_retries:
            tool_args = rematch_step_args(
                query=query,
                step=step,
                tool_name=tool_name,
                previous_args=entry.get("args") or tool_args,
                tool_results=tool_results,
                error=str(raw),
            )
            args_retries += 1
            continue

        if entry.get("code") not in {
            "unknown_tool",
            "invalid_tool_args",
            "tool_dependency_failed",
        }:
            entry["execution_failed"] = True
        return entry


def plan_execution_node(state: AgentState) -> dict[str, Any]:
    query = state.get("query") or ""
    plan: list[PlanStep] = list(state.get("plan") or [])
    tool_results = list(state.get("tool_results") or [])
    messages = state.get("messages")
    offset = state.get("step_index", 0)
    base_step = len(tool_results) - offset
    max_retries = get_planner_max_retries()
    max_reselects = get_tool_reselect_max_retries()
    reselect_count = state.get("tool_reselect_count", 0)
    attempts: list[ToolResult] = []

    for local_index, step in enumerate(plan[offset : plan_limit()], start=offset):
        entry = _run_step_with_rematch(
            query=query,
            step=step,
            step_idx=base_step + local_index,
            tool_results=tool_results,
            messages=messages,
            max_retries=max_retries,
        )
        attempts.append(entry)
        if entry.get("execution_failed"):
            can_retry = reselect_count < max_reselects
            if not can_retry:
                tool_results.append(entry)
            return {
                "tool_results": tool_results,
                "tool_attempts": attempts,
                "step_index": local_index,
                "failed_tool": entry if can_retry else None,
                "tool_reselect_count": reselect_count + int(can_retry),
                "execution_status": "retry" if can_retry else "failed",
            }
        tool_results.append(entry)
        reselect_count = 0

    had_failure = any(entry.get("ok") is False for entry in tool_results[base_step:])
    return {
        "tool_results": tool_results,
        "tool_attempts": attempts,
        "failed_tool": None,
        "step_index": len(plan),
        "tool_reselect_count": 0,
        "execution_status": "failed" if had_failure else "success",
    }


__all__ = ["plan_execution_node"]
