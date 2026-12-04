"""Node planner lập kế hoạch tool hoặc thay một bước thực thi lỗi."""

from __future__ import annotations

import json
from typing import Any

from pydantic import BaseModel, Field

from agent.errors import ModelOutputError
from agent.models import get_chat_model
from agent.nodes.util.prompt_context import evidence, recent_history
from agent.nodes.util.run_budget import plan_limit
from agent.nodes.util.structured_output import invoke_structured
from agent.prompts.planner import (
    PLANNER_REPLACEMENT_USER,
    PLANNER_RETRY_USER,
    PLANNER_SYSTEM,
    PLANNER_USER,
)
from agent.state import AgentState, PlanStep
from agent.tools.registry import tool_catalog_text, tool_result_paths_text
from agent.turn_context import turn_context_hint


class PlanOutput(BaseModel):
    reason: str = Field(min_length=1)
    steps: list[PlanStep]


def _parse_plan(result: Any, *, replacing: bool) -> PlanOutput:
    output = PlanOutput.model_validate(result)
    output.reason = output.reason.strip()
    if not output.reason:
        raise ValueError("Cần có reason.")
    if replacing and len(output.steps) != 1:
        raise ValueError("Cần đúng một bước thay thế.")
    output.steps = output.steps[: plan_limit()]
    return output


def planner_node(state: AgentState) -> dict[str, Any]:
    results = state.get("tool_results") or []
    failure = state.get("failed_tool")
    review = state.get("review")
    plan = list(state.get("plan") or [])
    index = state.get("step_index", 0)
    system = (
        PLANNER_SYSTEM.format(
            tool_catalog=tool_catalog_text(), tool_result_paths=tool_result_paths_text()
        )
        + turn_context_hint()
    )
    user = PLANNER_USER.format(
        query=state.get("query") or "",
        tool_results=evidence(results),
        next_index=len(results),
        review_reason=review.reason if review else "(không)",
        max_steps=plan_limit(),
    )
    if failure is not None:
        failure_context = {
            "step": failure["step"],
            "tool": failure["tool"],
            "code": failure.get("code"),
            "error": evidence([failure], limit=2200),
            "args": failure.get("args") or {},
            "purpose": plan[index].purpose,
        }
        failure_json = json.dumps(failure_context, ensure_ascii=False, default=str)
        remaining_json = json.dumps(
            [step.model_dump() for step in plan[index + 1 :]],
            ensure_ascii=False,
            default=str,
        )
        user += PLANNER_REPLACEMENT_USER.format(
            failed_step=failure_json[:5000],
            remaining_steps=remaining_json[:4000],
        )
    chat = [
        {"role": "system", "content": system},
        *recent_history(state.get("messages"), 6000),
        {"role": "user", "content": user},
    ]
    model = get_chat_model().with_structured_output(PlanOutput)

    def parse(result: Any) -> PlanOutput:
        return _parse_plan(result, replacing=failure is not None)

    try:
        output = invoke_structured(model, chat, parse)
    except ModelOutputError:
        output = invoke_structured(
            model,
            [
                *chat,
                {"role": "user", "content": PLANNER_RETRY_USER},
            ],
            parse,
        )

    if failure is not None:
        plan[index] = output.steps[0]
        return {"plan": plan, "plan_reason": output.reason, "failed_tool": None}
    return {
        "plan": output.steps,
        "plan_reason": output.reason,
        "step_index": 0,
        "tool_reselect_count": 0,
        "execution_status": "success",
    }
