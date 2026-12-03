"""llm_route: structured output None không được crash Pydantic."""

from __future__ import annotations

import json
from unittest.mock import patch

import httpx
import pytest
from openai import APIConnectionError

from agent.errors import ModelOutputError, ModelProviderError
from agent.models import llm_model_scope
from agent.nodes.planner import planner_node
from agent.routing import decide_review, decide_route
from agent.routing.llm_fallback import llm_review, llm_route
from agent.state import RouteDecision, initial_state


def test_llm_route_retries_then_fallback_on_none() -> None:
    class FakeLLM:
        def __init__(self) -> None:
            self.calls = 0

        def invoke(self, _msgs: list) -> None:
            self.calls += 1
            return None

    fake = FakeLLM()
    with patch(
        "agent.routing.llm_fallback.get_chat_model",
        return_value=type(
            "M",
            (),
            {"with_structured_output": staticmethod(lambda _schema: fake)},
        )(),
    ):
        decision = llm_route(query="tính gì đó", tool_catalog="- calc_solve: ...")

    assert fake.calls == 2
    assert isinstance(decision, RouteDecision)
    assert decision.route == "multi_plan"
    assert "structured_output_none" in decision.reason


def test_llm_route_ok_on_second_try() -> None:
    class FakeLLM:
        def __init__(self) -> None:
            self.calls = 0

        def invoke(self, _msgs: list) -> RouteDecision | None:
            self.calls += 1
            if self.calls == 1:
                return None
            return RouteDecision(route="multi_plan", reason="ok", decided_by="llm")

    fake = FakeLLM()
    with patch(
        "agent.routing.llm_fallback.get_chat_model",
        return_value=type(
            "M",
            (),
            {"with_structured_output": staticmethod(lambda _schema: fake)},
        )(),
    ):
        decision = llm_route(query="x", tool_catalog="- t")

    assert fake.calls == 2
    assert decision.route == "multi_plan"
    assert decision.reason == "ok"


@pytest.mark.parametrize(
    ("node", "kwargs"),
    [
        (llm_route, {"query": "x", "tool_catalog": ""}),
        (llm_review, {"query": "x", "tool_catalog": "", "tool_results": []}),
    ],
)
def test_provider_error_returns_stable_code(node, kwargs):
    with patch("agent.routing.llm_fallback.get_chat_model") as get_model:
        invoke = get_model.return_value.with_structured_output.return_value.invoke
        invoke.side_effect = APIConnectionError(
            message="upstream internal detail",
            request=httpx.Request("POST", "https://example.invalid"),
        )
        with pytest.raises(ModelProviderError) as error:
            node(**kwargs)
    invoke.assert_called_once()
    assert error.value.code == "model_provider_error"
    assert "upstream internal detail" not in str(error.value)


def test_fallback_llm_ignores_request_chat_model(monkeypatch):
    monkeypatch.setenv("OPENROUTER_DECISION_MODEL", "google/gemini-decision-1")
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-openrouter")

    def respond(client, request, **kwargs):
        assert str(request.url) == "https://openrouter.ai/api/v1/chat/completions"
        payload = json.loads(request.content)
        assert payload["model"] == "openai/gpt-6-luna"
        schema = payload["tools"][0]["function"]["name"]
        result = (
            {"route": "direct"} if schema == "RouteDecision" else {"next": "generate"}
        )
        message = {
            "role": "assistant",
            "tool_calls": [
                {
                    "id": "call_decision",
                    "type": "function",
                    "function": {"name": schema, "arguments": json.dumps(result)},
                }
            ],
        }
        return httpx.Response(
            200,
            request=request,
            json={"choices": [{"message": message, "finish_reason": "tool_calls"}]},
        )

    with (
        llm_model_scope("openrouter:anthropic/claude-haiku-5.5"),
        patch("agent.routing.decision.classify_choice", return_value=None) as choice,
        patch.object(httpx.Client, "send", autospec=True, side_effect=respond) as send,
    ):
        assert decide_route(query="hi", tool_catalog="").route == "direct"
        assert (
            decide_review(query="hi", tool_results=[], tool_catalog="").next
            == "generate"
        )
        assert choice.call_count == 2
        assert all(
            call.kwargs["model"] == "google/gemini-decision-1"
            for call in choice.call_args_list
        )
        assert send.call_count == 2


def test_planner_retries_empty_output():
    with patch("agent.nodes.planner.get_chat_model") as get_model:
        invoke = get_model.return_value.with_structured_output.return_value.invoke
        invoke.side_effect = [None, {"steps": [{"tool_name": "time_now"}]}]
        plan = planner_node(initial_state("Mấy giờ rồi?"))["plan"]
    assert invoke.call_count == 2
    assert plan[0].tool_name == "time_now"


def test_planner_stops_after_invalid_retry():
    with patch("agent.nodes.planner.get_chat_model") as get_model:
        invoke = get_model.return_value.with_structured_output.return_value.invoke
        invoke.side_effect = [None, {}]
        with pytest.raises(ModelOutputError, match="sai cấu trúc"):
            planner_node(initial_state("Mấy giờ rồi?"))
    assert invoke.call_count == 2
