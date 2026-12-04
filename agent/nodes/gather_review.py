"""Node kiểm tra kết quả tool bằng LLM của phiên."""

from __future__ import annotations

from typing import Any

from agent.models import get_chat_model
from agent.nodes.util.prompt_context import evidence, execution_evidence, recent_history
from agent.nodes.util.structured_output import invoke_structured
from agent.prompts.gather_review import REVIEW_SYSTEM, REVIEW_USER
from agent.state import DEFAULT_MAX_REVIEW_LOOPS, AgentState, ReviewDecision
from agent.tools.registry import tool_catalog_text
from agent.turn_context import turn_context_hint


def gather_review_node(state: AgentState) -> dict[str, Any]:
    count = state.get("review_count", 0)
    if count >= state.get("max_review_loops", DEFAULT_MAX_REVIEW_LOOPS):
        return {
            "review": ReviewDecision(next="generate", reason="Đã hết số vòng review."),
        }
    chat = [
        {
            "role": "system",
            "content": REVIEW_SYSTEM.format(tool_catalog=tool_catalog_text())
            + turn_context_hint(),
        },
        *recent_history(state.get("messages")),
        {
            "role": "user",
            "content": REVIEW_USER.format(
                query=state.get("query") or "",
                tool_results=evidence(execution_evidence(state)),
                execution_status=state.get("execution_status", "success"),
                plan_reason=state.get("plan_reason") or "(không có)",
            ),
        },
    ]
    llm = get_chat_model().with_structured_output(ReviewDecision)

    def parse(result: Any) -> ReviewDecision:
        review = ReviewDecision.model_validate(result)
        review.reason = review.reason.strip()
        if not review.reason:
            raise ValueError("Cần có lý do review.")
        return review

    return {"review": invoke_structured(llm, chat, parse), "review_count": count + 1}
