"""Khung LangGraph: lắp node + edge. Logic chi tiết nằm trong nodes/.

Chưa gắn: retrieve / guard.
"""

from __future__ import annotations

import asyncio
from functools import lru_cache
from typing import Any, Literal

from langchain_core.runnables.config import DEFAULT_RECURSION_LIMIT
from langgraph.graph import END, START, StateGraph

from agent.nodes import (
    gather_review_node,
    generate_node,
    orchestrator_node,
    plan_execution_node,
    planner_node,
)
from agent.nodes.util.run_budget import budget_scope, invoke_with_deadline
from agent.state import DEFAULT_MAX_REVIEW_LOOPS, AgentState, initial_state


def _route_after_orchestrator(state: AgentState) -> Literal["plan", "generate"]:
    return state["route"].next


def _route_after_review(state: AgentState) -> Literal["generate", "planner"]:
    review = state.get("review")
    return "planner" if review and review.next == "plan" else "generate"


def build_graph() -> StateGraph:
    """Đăng ký node và cạnh của luồng lập plan dùng chung."""
    graph = StateGraph(AgentState)
    graph.add_node("orchestrator", orchestrator_node)
    graph.add_node("planner", planner_node)
    graph.add_node("plan_execution", plan_execution_node)
    graph.add_node("gather_review", gather_review_node)
    graph.add_node("generate", generate_node)

    graph.add_edge(START, "orchestrator")
    graph.add_conditional_edges(
        "orchestrator",
        _route_after_orchestrator,
        {"plan": "planner", "generate": "generate"},
    )
    graph.add_edge("planner", "plan_execution")
    graph.add_edge("plan_execution", "gather_review")
    graph.add_conditional_edges("gather_review", _route_after_review)
    graph.add_edge("generate", END)
    return graph


@lru_cache(maxsize=1)
def get_compiled_graph():
    """Graph đã compile (cache 1 instance)."""
    return build_graph().compile()


def clear_graph_cache() -> None:
    get_compiled_graph.cache_clear()


def graph_recursion_limit(state: AgentState) -> int:
    review_loops = max(0, state.get("max_review_loops", DEFAULT_MAX_REVIEW_LOOPS))
    return max(DEFAULT_RECURSION_LIMIT, 3 * (review_loops + 1) + 4)


def run_agent(
    query: str,
    *,
    user_id: str = "",
    messages: list | None = None,
    model: str | None = None,
    **kwargs: Any,
) -> AgentState:
    """Invoke → state cuối (đọc `answer`). Dùng ainvoke vì generate là async."""
    from agent.models import llm_model_scope

    state = initial_state(
        query, user_id=user_id, messages=messages, model=model, **kwargs
    )
    graph = get_compiled_graph().with_config(
        recursion_limit=graph_recursion_limit(state)
    )
    with llm_model_scope(model), budget_scope() as budget:
        return asyncio.run(invoke_with_deadline(graph, state, budget))


__all__ = [
    "build_graph",
    "get_compiled_graph",
    "clear_graph_cache",
    "graph_recursion_limit",
    "run_agent",
    "initial_state",
]
