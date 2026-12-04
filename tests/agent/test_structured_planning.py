"""Structured output và model scope của planner/review qua Chat Completions."""

import asyncio
import json
from unittest.mock import patch

import httpx
import pytest
from openai import APIConnectionError

from agent.errors import ModelOutputError, ModelProviderError
from agent.models import clear_chat_model_cache, get_chat_model, llm_model_scope
from agent.nodes.gather_review import gather_review_node
from agent.nodes.planner import planner_node
from agent.reasoning import Reasoning
from agent.state import initial_state


def test_async_chat_model_cache_is_scoped_to_event_loop(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-openrouter")

    async def get_cached_model():
        model = get_chat_model()
        assert model is get_chat_model()
        return model

    clear_chat_model_cache()
    try:
        first = asyncio.run(get_cached_model())
        second = asyncio.run(get_cached_model())
        assert first is not second
    finally:
        clear_chat_model_cache()


@pytest.mark.parametrize("node", [planner_node, gather_review_node])
def test_provider_error_returns_stable_code(node):
    with patch(f"{node.__module__}.get_chat_model") as get_model:
        invoke = get_model.return_value.with_structured_output.return_value.invoke
        invoke.side_effect = APIConnectionError(
            message="upstream internal detail",
            request=httpx.Request("POST", "https://example.invalid"),
        )
        with pytest.raises(ModelProviderError) as error:
            node(initial_state("x"))
    invoke.assert_called_once()
    assert error.value.code == "model_provider_error"
    assert "upstream internal detail" not in str(error.value)


@pytest.mark.parametrize(
    ("model", "reasoning", "expected"),
    [
        ("anthropic/claude-haiku-5.5", None, {"effort": "medium"}),
        ("openai/gpt-6-luna", Reasoning(effort="max"), {"effort": "max"}),
        ("nvidia/nemotron-3.5-super-vl:free", None, None),
        (
            "nvidia/nemotron-3.5-super-vl:free",
            Reasoning(enabled=False),
            {"enabled": False},
        ),
    ],
)
def test_planner_and_review_use_requested_openrouter_model(
    monkeypatch, model, reasoning, expected
):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-openrouter")
    monkeypatch.setenv("OPENAI_REASONING_MAX_TOKENS", "1024")
    monkeypatch.setenv("OPENAI_GENERATE_MAX_TOKENS", "2048")

    def respond(_client, request, **_kwargs):
        assert str(request.url) == "https://openrouter.ai/api/v1/chat/completions"
        payload = json.loads(request.content)
        assert payload["model"] == model
        assert payload.get("reasoning") == expected
        schema = payload["tools"][0]["function"]["name"]
        assert payload["max_completion_tokens"] == 1024
        result = (
            {"next": "generate", "reason": "Có đủ dữ liệu."}
            if schema == "ReviewDecision"
            else {"reason": "Cần thời gian.", "steps": [{"tool_name": "time_now"}]}
        )
        return httpx.Response(
            200,
            request=request,
            json={
                "choices": [
                    {
                        "finish_reason": "tool_calls",
                        "message": {
                            "role": "assistant",
                            "tool_calls": [
                                {
                                    "id": "call_chat",
                                    "type": "function",
                                    "function": {
                                        "name": schema,
                                        "arguments": json.dumps(result),
                                    },
                                }
                            ],
                        },
                    }
                ]
            },
        )

    with (
        llm_model_scope(f"openrouter:{model}", reasoning),
        patch.object(httpx.Client, "send", autospec=True, side_effect=respond) as send,
    ):
        state = initial_state("Mấy giờ rồi?")
        assert planner_node(state)["plan"][0].tool_name == "time_now"
        assert gather_review_node(state)["review"].next == "generate"
    assert send.call_count == 2


def test_planner_retries_empty_output():
    with patch("agent.nodes.planner.get_chat_model") as get_model:
        invoke = get_model.return_value.with_structured_output.return_value.invoke
        invoke.side_effect = [
            None,
            {
                "reason": "Cần giờ hiện tại.",
                "steps": [{"tool_name": "time_now"}],
            },
        ]
        plan = planner_node(initial_state("Mấy giờ rồi?"))["plan"]
    assert invoke.call_count == 2
    assert plan[0].tool_name == "time_now"


@pytest.mark.parametrize(
    "invalid",
    [
        {},
        {"reason": " ", "steps": []},
        {"reason": "Cần tool.", "steps": "time_now"},
    ],
)
def test_planner_stops_after_invalid_retry(invalid):
    with patch("agent.nodes.planner.get_chat_model") as get_model:
        invoke = get_model.return_value.with_structured_output.return_value.invoke
        invoke.side_effect = [None, invalid]
        with pytest.raises(ModelOutputError, match="sai cấu trúc"):
            planner_node(initial_state("Mấy giờ rồi?"))
    assert invoke.call_count == 2
