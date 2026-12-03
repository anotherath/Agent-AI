import asyncio
import json
from time import monotonic
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest

from agent.graph import run_agent
from agent.nodes.tool_select import tool_select_node
from agent.nodes.util.prompt_context import evidence, recent_history
from agent.nodes.util.run_budget import (
    RunBudget,
    RunTimeout,
    budget_scope,
    invoke_with_deadline,
)
from agent.state import RouteDecision, ToolPick, initial_state
from agent.tools.calc.calc_solve import _solve
from agent.tools.registry import get_tool


def test_single_tool_fallback_uses_two_models(monkeypatch):
    monkeypatch.setenv("OPENROUTER_DECISION_MODEL", "google/gemini-decision-1")
    monkeypatch.setattr("agent.routing.decision.classify_choice", lambda **_: None)
    monkeypatch.setenv("TAVILY_API_KEY", "test-tavily")
    calls = []
    tool_calls = []

    def route(messages):
        calls.append("orchestrator")
        assert "Hôm nay thời tiết" in str(messages)
        assert "Bạn ở đâu?" in str(messages)
        return RouteDecision(
            route="single_tool",
            tool_name="tavily_search",
            tool_args={"query": "thời tiết Hà Nội hôm nay"},
        )

    async def generate(messages):
        calls.append("generate")
        assert "nắng 28 độ" in str(messages)
        yield SimpleNamespace(content="Hà Nội nắng 28 độ.")

    def search(query, **kwargs):
        tool_calls.append(query)
        return '{"weather":"nắng 28 độ"}'

    monkeypatch.setattr(
        "agent.routing.llm_fallback.get_chat_model",
        lambda **_: SimpleNamespace(
            with_structured_output=lambda _: SimpleNamespace(invoke=route)
        ),
    )
    monkeypatch.setattr(
        "agent.nodes.generate.get_chat_model",
        lambda **_: SimpleNamespace(astream=generate),
    )
    monkeypatch.setattr(get_tool("tavily_search"), "func", search)
    with budget_scope() as budget:
        state = run_agent(
            "Tôi ở Hà Nội",
            messages=[
                {"role": "user", "content": "Hôm nay thời tiết thế nào?"},
                {"role": "assistant", "content": "Bạn ở đâu?"},
            ],
        )
    assert state["answer"] == "Hà Nội nắng 28 độ."
    assert calls == ["orchestrator", "generate"]
    assert tool_calls == ["thời tiết Hà Nội hôm nay"]
    assert (budget.model_calls, budget.tool_calls) == (2, 1)


@pytest.mark.parametrize("name,args", [("unknown", {}), ("calc_solve", {})])
def test_invalid_route_proposal_uses_existing_picker(monkeypatch, name, args):
    fallback = Mock(return_value=ToolPick(tool_name="no_tool"))
    monkeypatch.setattr("agent.nodes.tool_select.pick_single_tool", fallback)
    state = initial_state("x")
    state["route"] = RouteDecision(route="single_tool", tool_name=name, tool_args=args)

    assert tool_select_node(state)["tool_pick"].tool_name == "no_tool"
    fallback.assert_called_once()


@pytest.mark.parametrize(
    "retries, mode, expected_calls",
    [
        (None, "repair", 2),
        (0, "repeat", 1),
        (2, "repeat", 3),
        (2, "abandon", 1),
        (12, "repeat", 13),
    ],
)
def test_single_tool_error_reselects_without_review(
    monkeypatch, retries, mode, expected_calls
):
    if retries is None:
        monkeypatch.delenv("TOOL_RESELECT_MAX_RETRIES", raising=False)
    else:
        monkeypatch.setenv("TOOL_RESELECT_MAX_RETRIES", str(retries))

    initial = RouteDecision(
        route="single_tool", tool_name="calc_evaluate", tool_args={"expression": "2+?"}
    )
    monkeypatch.setattr("agent.nodes.orchestrator.decide_route", lambda **_: initial)
    review = Mock(side_effect=AssertionError("tool failure entered review"))
    monkeypatch.setattr("agent.nodes.gather_review.decide_review", review)

    calls = []

    def evaluate(expression, **_):
        calls.append(expression)
        if expression == "2+2":
            return '{"numeric":4}'
        return '{"error":"invalid expression","code":"invalid_tool_args"}'

    def reselect(messages):
        failure = messages[-1]["content"]
        assert all(
            value in failure for value in ("calc_evaluate", "2+?", "invalid_tool_args")
        )
        if mode == "abandon":
            return ToolPick(tool_name="no_tool")
        return ToolPick(
            tool_name="calc_evaluate",
            tool_args={"expression": "2+2" if mode == "repair" else "2+?"},
        )

    async def generate(_messages):
        yield SimpleNamespace(content="Đã xử lý.")

    selector = Mock()
    invoke = selector.with_structured_output.return_value.invoke
    invoke.side_effect = reselect
    monkeypatch.setattr("agent.nodes.util.tool_pick.get_chat_model", lambda: selector)
    monkeypatch.setattr(
        "agent.nodes.generate.get_chat_model",
        lambda **_: SimpleNamespace(astream=generate),
    )
    monkeypatch.setattr(get_tool("calc_evaluate"), "func", evaluate)

    state = run_agent("Tính 2 cộng 2")

    assert state["answer"] == "Đã xử lý."
    assert state["tool_reselect_count"] == 0
    assert len(calls) == expected_calls
    assert invoke.call_count == (1 if mode == "abandon" else expected_calls - 1)
    assert any(
        entry.get("ok") and not entry.get("skipped") for entry in state["tool_results"]
    ) == (mode == "repair")
    review.assert_not_called()


def test_prompt_budgets_keep_recent_turn_and_leave_evidence_intact():
    messages = [{"role": "user", "content": "á" * 2000}] * 40
    messages += [{"role": "assistant", "content": "Bạn ở đâu?"}]
    history = recent_history(messages)
    assert len(history) < len(messages)
    assert sum(len(m["content"].encode()) + 24 for m in history) <= 2000
    assert history[-1] == messages[-1]
    assert history[-2]["role"] == "user"

    tool_results = [
        {"step": 0, "ok": True, "result": {"large": "a" * 9000, "path": "value"}}
    ]
    packed = evidence(tool_results)
    assert len(packed.encode()) <= 4000
    assert json.loads(packed)[0]["step"] == 0
    assert tool_results[0]["result"]["path"] == "value"
    assert len(tool_results[0]["result"]["large"]) == 9000


def test_agent_keeps_calling_fallback_and_tools_until_review_limit(monkeypatch):
    monkeypatch.setenv("OPENROUTER_DECISION_MODEL", "test/decision")
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-openrouter")
    reviews = []

    def respond(url, *, json, **_):
        request = httpx.Request("POST", url)
        if "review" in json["questions"]:
            return httpx.Response(429, request=request)
        return httpx.Response(
            200,
            request=request,
            json={
                "answers": {
                    "route": {
                        "type": "choice",
                        "choice": "multi_plan",
                        "confidence": 1,
                        "probabilities": {
                            "direct": 0,
                            "single_tool": 0,
                            "multi_plan": 1,
                        },
                    }
                }
            },
        )

    def review(_messages):
        reviews.append("fallback")
        return {"next": "multi_plan"}

    async def generate(_messages):
        yield SimpleNamespace(content="Đã hoàn thành.")

    planner = Mock()
    planner.with_structured_output.return_value.invoke.return_value = {
        "steps": [{"tool_name": "time_now"}]
    }
    fallback = Mock()
    fallback.with_structured_output.return_value.invoke.side_effect = review
    monkeypatch.setattr("agent.routing.decisions_client.httpx.post", respond)
    monkeypatch.setattr(
        "agent.routing.llm_fallback.get_chat_model", lambda **_: fallback
    )
    monkeypatch.setattr("agent.nodes.planner.get_chat_model", lambda: planner)
    monkeypatch.setattr(
        "agent.nodes.generate.get_chat_model",
        lambda **_: SimpleNamespace(astream=generate),
    )
    monkeypatch.setattr(get_tool("time_now"), "func", lambda **_: '{"time":"12:00"}')

    with budget_scope() as budget:
        state = run_agent("Thu thập dữ liệu theo kế hoạch", max_review_loops=9)

    assert state["answer"] == "Đã hoàn thành."
    assert state["review"].reason == "max_review_loops exceeded"
    assert len(reviews) == 9
    assert len(state["tool_results"]) == budget.tool_calls == 10
    assert budget.model_calls == 30


def test_deadline_interrupts_graph():
    async def hanging(_):
        await asyncio.sleep(60)

    budget = RunBudget(deadline=monotonic() + 0.03)
    with pytest.raises(RunTimeout):
        asyncio.run(invoke_with_deadline(SimpleNamespace(ainvoke=hanging), {}, budget))


def test_calculator_complex_and_real_solution_types():
    complex_result = json.loads(_solve("x^2 + 1 = 0", "x"))
    assert set(complex_result["solutions"]) == {"-I", "I"}
    assert all(
        isinstance(v, str) and "I" in v for v in complex_result["solutions_numeric"]
    )

    real_result = json.loads(_solve("x^2 = 4", "x"))
    assert real_result["solutions_numeric"] == [-2.0, 2.0]
    assert all(isinstance(v, float) for v in real_result["solutions_numeric"])


def test_planner_limits_oversized_output(monkeypatch):
    from agent.nodes.planner import planner_node

    monkeypatch.setenv("AGENT_MAX_PLAN_STEPS", "3")
    llm = Mock()
    llm.with_structured_output.return_value.invoke.return_value = {
        "steps": [{"tool_name": "time_now"} for _ in range(12)]
    }
    monkeypatch.setattr("agent.nodes.planner.get_chat_model", lambda: llm)

    assert len(planner_node(initial_state("Mấy giờ rồi?"))["plan"]) == 3
