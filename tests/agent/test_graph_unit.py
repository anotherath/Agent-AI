"""Unit tests graph wiring + cascade routing (mock Decisions API/LLM)."""

from __future__ import annotations

from unittest.mock import patch

import httpx
import pytest

from agent.graph import build_graph, clear_graph_cache
from agent.state import RouteDecision, initial_state


def test_build_graph_has_expected_nodes():
    g = build_graph()
    names = set(g.nodes)
    for node in (
        "orchestrator",
        "tool_select",
        "tool_execution",
        "planner",
        "plan_execution",
        "gather_review",
        "generate",
    ):
        assert node in names
    assert "single_tool" not in names
    assert "multi_plan" not in names
    assert "plan" not in names  # node lập plan tên planner; state.plan vẫn là data
    assert "retrieve" not in names
    assert "input_guard" not in names
    assert "output_guard" not in names


def test_orchestrator_direct_to_generate(monkeypatch):
    monkeypatch.setenv("TAVILY_API_KEY", "")
    clear_graph_cache()
    decision = RouteDecision(
        route="direct",
        reason="chào",
        decided_by="llm",
    )

    def fake_generate(state):
        return {"answer": "Xin chào!"}

    with (
        patch("agent.nodes.orchestrator.decide_route", return_value=decision),
        patch("agent.graph.generate_node", new=fake_generate),
    ):
        clear_graph_cache()
        # compile mới để bind mock node
        from agent.graph import build_graph

        graph = build_graph().compile()
        out = graph.invoke(initial_state("Chào bạn"))
    assert out["answer"] == "Xin chào!"
    assert out["route"].route == "direct"


def test_catalog_tracks_optional_tavily(monkeypatch):
    from agent.nodes.generate import build_generate_messages
    from agent.tools.registry import (
        known_tool_names,
        tool_catalog_text,
        tool_result_paths_text,
    )

    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test-only")
    assert "tavily_search" in known_tool_names()
    monkeypatch.setenv("TAVILY_API_KEY", "")
    assert "tavily_search" not in known_tool_names()
    assert "tavily_search" not in tool_catalog_text()
    assert "tavily_search" not in tool_result_paths_text()
    assert {"time_now", "calc_evaluate"} <= known_tool_names()
    messages = build_generate_messages(
        initial_state("Tin mới hôm nay?"), max_tokens=256
    )
    assert "Tìm kiếm web hiện không khả dụng" in messages[0]["content"]


def test_gather_review_budget_forces_generate():
    from agent.nodes.gather_review import gather_review_node

    state = initial_state("q", max_review_loops=1)
    state["review_count"] = 1
    state["tool_results"] = [{"step": 0, "tool": "time_now", "ok": True}]

    with patch("agent.nodes.gather_review.decide_review") as mocked:
        out = gather_review_node(state)
        mocked.assert_not_called()
    assert out["review"].next == "generate"
    assert "max_review_loops" in out["review"].reason


@pytest.mark.parametrize(
    "question_id, choice", [("route", "direct"), ("review", "generate")]
)
def test_openrouter_decision_high_conf(monkeypatch, question_id, choice):
    from agent.nodes.util.run_budget import budget_scope
    from agent.routing.decision import decide_review, decide_route

    monkeypatch.setenv("OPENROUTER_API_KEY", "test-openrouter")
    monkeypatch.setenv("OPENROUTER_DECISION_MODEL", "google/gemini-decision-1")

    def respond(url, *, headers, json, timeout):
        assert url == "https://openrouter.ai/api/alpha/decisions"
        assert headers["Authorization"] == "Bearer test-openrouter"
        assert json["model"] == "google/gemini-decision-1"
        assert json["state"]["query"] == "hi"
        question = json["questions"][question_id]
        assert question["type"] == "choice"
        assert question["instructions"]
        assert choice in question["criteria"]
        assert timeout > 0
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={
                "answers": {
                    question_id: {
                        "type": "choice",
                        "choice": choice,
                        "confidence": 0.95,
                        "probabilities": {
                            option: float(option == choice)
                            for option in question["criteria"]
                        },
                    }
                }
            },
        )

    with (
        patch("agent.routing.decisions_client.httpx.post", side_effect=respond) as post,
        patch(f"agent.routing.decision.llm_{question_id}") as llm,
        budget_scope() as budget,
    ):
        if question_id == "route":
            decision = decide_route(query="hi", tool_catalog="- time_now: now")
            assert decision.route == choice
        else:
            decision = decide_review(query="hi", tool_results=[], tool_catalog="")
            assert decision.next == choice
        llm.assert_not_called()
        post.assert_called_once()
        assert budget.model_calls == 1
    assert decision.decided_by == "decisions"
    assert decision.confidence == 0.95


def test_decide_route_low_conf_falls_back_llm(monkeypatch):
    from agent.routing.decision import decide_route
    from agent.routing.decisions_client import ChoiceResult

    monkeypatch.setenv("OPENROUTER_DECISION_MODEL", "google/gemini-decision-1")
    choice = ChoiceResult(
        choice="direct",
        confidence=0.2,
        probabilities={"direct": 0.4, "single_tool": 0.3, "multi_plan": 0.3},
    )
    fallback = RouteDecision(route="single_tool", decided_by="llm")
    with (
        patch("agent.routing.decision.classify_choice", return_value=choice),
        patch("agent.routing.decision.llm_route", return_value=fallback) as llm,
    ):
        decision = decide_route(query="mấy giờ", tool_catalog="- time_now: now")
        llm.assert_called_once()
    assert decision.route == "single_tool"
    assert decision.decided_by == "llm"


def test_knobs_from_env(monkeypatch):
    from agent import config
    from agent.state import initial_state

    monkeypatch.setenv("MAX_REVIEW_LOOPS", "3")
    monkeypatch.setenv("OPENROUTER_DECISION_CONFIDENCE_THRESHOLD", "0.8")
    assert config.get_max_review_loops() == 3
    assert config.get_decision_confidence_threshold() == 0.8
    state = initial_state("hi")
    assert state["max_review_loops"] == 3
    assert state["decision_confidence_threshold"] == 0.8


@pytest.mark.parametrize("raw, expected", [("", 0.65), ("0", 0), ("1", 1)])
def test_confidence_threshold_accepts_range_and_default(monkeypatch, raw, expected):
    monkeypatch.setenv("OPENROUTER_DECISION_CONFIDENCE_THRESHOLD", raw)
    assert initial_state("hi")["decision_confidence_threshold"] == expected


@pytest.mark.parametrize("raw", ["nan", "inf", "-inf", "-0.01", "1.2", "invalid"])
def test_invalid_confidence_threshold_stops_before_routing(monkeypatch, raw):
    from agent.errors import InvalidDecisionConfidenceThresholdError
    from agent.graph import run_agent

    monkeypatch.setenv("OPENROUTER_DECISION_CONFIDENCE_THRESHOLD", raw)
    with patch("agent.nodes.orchestrator.decide_route") as route:
        with pytest.raises(InvalidDecisionConfidenceThresholdError):
            run_agent("hi")
        route.assert_not_called()


def test_invalid_confidence_threshold_override():
    from agent.errors import InvalidDecisionConfidenceThresholdError

    with pytest.raises(InvalidDecisionConfidenceThresholdError):
        initial_state("hi", decision_confidence_threshold=float("nan"))


@pytest.mark.parametrize("missing", ["OPENROUTER_DECISION_MODEL", "OPENROUTER_API_KEY"])
def test_missing_decision_config_stops_before_fallback(monkeypatch, missing):
    from agent.errors import DecisionModelConfigurationError
    from agent.llm_providers import MissingModelCredentialError
    from agent.routing.decision import decide_route

    monkeypatch.setenv("OPENROUTER_DECISION_MODEL", "google/gemini-decision-1")
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-openrouter")
    monkeypatch.delenv(missing)
    error = (
        DecisionModelConfigurationError
        if missing == "OPENROUTER_DECISION_MODEL"
        else MissingModelCredentialError
    )

    with (
        patch("agent.routing.decisions_client.httpx.post") as post,
        patch("agent.routing.decision.llm_route") as llm,
    ):
        with pytest.raises(error):
            decide_route(query="hi", tool_catalog="")
        post.assert_not_called()
        llm.assert_not_called()


@pytest.mark.parametrize("status", [200, 429])
def test_openrouter_invalid_response_falls_back_llm(monkeypatch, status):
    from agent.routing.decision import decide_route

    monkeypatch.setenv("OPENROUTER_API_KEY", "test-openrouter")
    monkeypatch.setenv("OPENROUTER_DECISION_MODEL", "perplexity/pplx-decider-v1.3:free")
    fallback = RouteDecision(route="direct", decided_by="llm")
    response = httpx.Response(
        status,
        request=httpx.Request("POST", "https://openrouter.ai/api/alpha/decisions"),
        json={"answers": {}},
    )
    with (
        patch(
            "agent.routing.decisions_client.httpx.post", return_value=response
        ) as post,
        patch("agent.routing.decision.llm_route", return_value=fallback) as llm,
    ):
        assert decide_route(query="hi", tool_catalog="") == fallback
        assert (
            post.call_args.kwargs["json"]["model"]
            == "perplexity/pplx-decider-v1.3:free"
        )
        llm.assert_called_once()
