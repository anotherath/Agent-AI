"""Định tuyến bằng OpenRouter Decisions và fallback ở ranh giới confidence."""

from unittest.mock import patch

import httpx
import pytest

from agent.nodes.orchestrator import orchestrator_node
from agent.nodes.util.run_budget import budget_scope
from agent.state import initial_state


@pytest.mark.parametrize(
    ("status", "choice", "confidence", "expected"),
    [
        (200, "plan", 0.81, "plan"),
        (200, "plan", 0.80, "generate"),
        (200, "plan", 0.79, "generate"),
        (200, "unknown", 0.99, "generate"),
        (200, "plan", "invalid", "generate"),
        (429, "plan", 0.99, "generate"),
    ],
)
def test_orchestrator_threshold_and_fallback(
    monkeypatch, status, choice, confidence, expected
):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-openrouter")
    monkeypatch.setenv("OPENROUTER_DECISION_MODEL", "perplexity/pplx-decider-v1.3:free")
    monkeypatch.setenv("OPENROUTER_DECISION_CONFIDENCE_THRESHOLD", "0.80")
    monkeypatch.setenv("OPENROUTER_DECISION_TIMEOUT", "3")
    monkeypatch.setenv("AGENT_MODEL_TIMEOUT", "30")
    request = httpx.Request("POST", "https://openrouter.ai/api/alpha/decisions")
    response = httpx.Response(
        status,
        request=request,
        json={
            "answers": {
                "route": {"type": "choice", "choice": choice, "confidence": confidence},
            }
        },
    )

    with (
        patch(
            "agent.nodes.util.decisions_client.httpx.post", return_value=response
        ) as post,
        patch("agent.nodes.orchestrator.get_chat_model") as llm,
        budget_scope() as budget,
    ):
        invoke = llm.return_value.with_structured_output.return_value.invoke
        invoke.return_value = {"next": "generate", "reason": "Đã có đủ ngữ cảnh."}
        decision = orchestrator_node(initial_state("Xin chào!"))["route"]

    assert decision.next == expected
    assert post.call_args.args == (str(request.url),)
    payload = post.call_args.kwargs["json"]
    assert payload["model"] == "perplexity/pplx-decider-v1.3:free"
    assert payload["state"]["query"] == "Xin chào!"
    assert set(payload["questions"]["route"]["criteria"]) == {"plan", "generate"}
    assert post.call_args.kwargs["timeout"] == 3
    assert invoke.call_count == int(expected == "generate")
    assert budget.model_calls == 1 + invoke.call_count


def test_orchestrator_falls_back_on_timeout(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-openrouter")
    with (
        patch(
            "agent.nodes.util.decisions_client.httpx.post",
            side_effect=httpx.ReadTimeout("timed out"),
        ),
        patch("agent.nodes.orchestrator.get_chat_model") as llm,
    ):
        llm.return_value.with_structured_output.return_value.invoke.return_value = {
            "next": "plan",
            "reason": "Cần tra cứu.",
        }
        assert (
            orchestrator_node(initial_state("Tin mới hôm nay?"))["route"].next == "plan"
        )
