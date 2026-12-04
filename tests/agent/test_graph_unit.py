"""Kiểm thử graph và cấu hình planner/review."""

from types import SimpleNamespace
from unittest.mock import patch

from agent.graph import build_graph, run_agent
from agent.nodes.gather_review import gather_review_node
from agent.nodes.util.decisions_client import ChoiceResult
from agent.nodes.util.run_budget import budget_scope
from agent.state import initial_state


def test_build_graph_has_expected_nodes():
    assert set(build_graph().nodes) == {
        "orchestrator",
        "planner",
        "plan_execution",
        "gather_review",
        "generate",
    }


def test_orchestrator_sends_direct_reply_to_generate():
    async def answer(_messages):
        yield SimpleNamespace(content="Xin chào!")

    with (
        patch(
            "agent.nodes.orchestrator.classify_choice",
            return_value=ChoiceResult("generate", 0.9),
        ) as decider,
        patch("agent.nodes.planner.get_chat_model") as planner,
        patch(
            "agent.nodes.generate.get_chat_model",
            return_value=SimpleNamespace(astream=answer),
        ),
        patch("agent.nodes.gather_review.get_chat_model") as review,
        budget_scope() as budget,
    ):
        out = run_agent("Chào bạn")
    assert out["answer"] == "Xin chào!"
    assert out["route"].next == "generate"
    assert not out["tool_results"]
    assert budget.model_calls == 1
    decider.assert_called_once()
    planner.assert_not_called()
    review.assert_not_called()


def test_catalog_tracks_optional_tavily_extract(monkeypatch):
    from agent.nodes.generate import build_generate_messages
    from agent.tools.registry import (
        known_tool_names,
        tool_catalog_text,
        tool_result_paths_text,
    )

    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test-only")
    assert {"ddgs_search", "tavily_extract"} <= known_tool_names()
    monkeypatch.setenv("TAVILY_API_KEY", "")
    assert "tavily_extract" not in known_tool_names()
    assert "ddgs_search" in tool_catalog_text()
    assert "ddgs_search" in tool_result_paths_text()
    assert {"time_now", "calc_evaluate"} <= known_tool_names()
    messages = build_generate_messages(
        initial_state("Tin mới hôm nay?"), max_tokens=256
    )
    assert "Tìm kiếm web hiện không khả dụng" not in messages[0]["content"]


def test_gather_review_budget_forces_generate(monkeypatch):
    monkeypatch.setenv("MAX_REVIEW_LOOPS", "1")
    state = initial_state("q")
    state["review_count"] = 1
    with patch("agent.nodes.gather_review.get_chat_model") as model:
        out = gather_review_node(state)
    model.assert_not_called()
    assert out["review"].next == "generate"
    assert out["review"].reason
