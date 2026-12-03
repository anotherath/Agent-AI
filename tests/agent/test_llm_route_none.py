"""llm_route: structured output None không được crash Pydantic."""

from __future__ import annotations

from unittest.mock import patch

import httpx
import pytest
from openai import APIConnectionError

from agent.errors import ModelOutputError, ModelProviderError
from agent.nodes.planner import planner_node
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
