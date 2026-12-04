"""Unit tests for step_delta emission in iter_agent_events."""

from __future__ import annotations

import asyncio
from typing import Any
from unittest.mock import MagicMock, patch

from agent.nodes.util.decisions_client import ChoiceResult
from app.services.agent_run import iter_agent_events


class _FakeChunk:
    def __init__(self, content: str) -> None:
        self.content = content


class _NullTrace:
    def __enter__(self) -> dict[str, Any]:
        return {"config": {}, "root": None}

    def __exit__(self, *_args: Any) -> None:
        return None


async def _fake_astream_events(_state: Any, config: Any = None, version: str = "v2"):
    assert version == "v2"
    _ = config
    yield {
        "event": "on_chain_start",
        "name": "planner",
        "metadata": {"langgraph_node": "planner"},
        "data": {},
    }
    yield {
        "event": "on_chat_model_start",
        "name": "ChatModel",
        "metadata": {"langgraph_node": "planner"},
        "data": {},
    }
    yield {
        "event": "on_chain_end",
        "name": "planner",
        "metadata": {"langgraph_node": "planner"},
        "data": {"output": {"plan": [], "plan_reason": "Cần tra cứu."}},
    }
    yield {
        "event": "on_chain_start",
        "name": "plan_execution",
        "metadata": {"langgraph_node": "plan_execution"},
        "data": {},
    }
    yield {
        "event": "on_tool_start",
        "name": "tavily_search",
        "metadata": {"langgraph_node": "plan_execution"},
        "data": {"input": {"query": "cats"}},
    }
    yield {
        "event": "on_tool_end",
        "name": "tavily_search",
        "metadata": {"langgraph_node": "plan_execution"},
        "data": {"output": '[{"title":"Cat"}]', "input": {"query": "cats"}},
    }
    yield {
        "event": "on_chain_end",
        "name": "plan_execution",
        "metadata": {"langgraph_node": "plan_execution"},
        "data": {
            "output": {
                "tool_attempts": [{"tool": "tavily_search", "ok": True}],
            }
        },
    }
    yield {
        "event": "on_chain_start",
        "name": "generate",
        "metadata": {"langgraph_node": "generate"},
        "data": {},
    }
    yield {
        "event": "on_chat_model_stream",
        "name": "ChatModel",
        "metadata": {"langgraph_node": "generate"},
        "data": {"chunk": _FakeChunk("hello")},
    }
    yield {
        "event": "on_chain_end",
        "name": "generate",
        "metadata": {"langgraph_node": "generate"},
        "data": {"output": {"answer": "hello"}},
    }


def test_iter_agent_events_emits_step_delta() -> None:
    graph = MagicMock()
    graph.astream_events = _fake_astream_events

    async def _collect() -> list[dict[str, Any]]:
        return [
            evt
            async for evt in iter_agent_events(
                query="cats?",
                user_id="u1",
                history=[],
                run_id="run-1",
            )
        ]

    with (
        patch("app.services.agent_run.get_compiled_graph", return_value=graph),
        patch(
            "app.services.agent_run.chat_turn_trace",
            side_effect=lambda **_kwargs: _NullTrace(),
        ),
        patch("app.services.agent_run.flush_langfuse"),
    ):
        events = asyncio.run(_collect())

    kinds = [e["event"] for e in events]
    assert kinds.count("step_delta") >= 3
    assert "step_started" in kinds
    assert "step_finished" in kinds
    assert "message_delta" in kinds
    assert kinds[-1] == "message_completed"

    deltas = [e for e in events if e["event"] == "step_delta"]
    texts = [d["data"]["text"] for d in deltas]
    assert any("Planning next moves" in t for t in texts)
    assert any("Using · tavily_search" in t for t in texts)

    started_ids = {e["data"]["step_id"] for e in events if e["event"] == "step_started"}
    for d in deltas:
        assert d["data"]["step_id"] in started_ids


def test_failed_plan_steps_and_generation_error_are_streamed_without_raw_details():
    async def fake_stream(*_args, **_kwargs):
        yield {"event": "on_chain_start", "name": "plan_execution"}
        yield {
            "event": "on_tool_end",
            "name": "tavily_search",
            "metadata": {"langgraph_node": "plan_execution"},
            "data": {"output": '{"error": "private diagnostic"}'},
        }
        yield {
            "event": "on_chain_end",
            "name": "plan_execution",
            "data": {
                "output": {
                    "tool_attempts": [
                        {"tool": "time_now", "step": 0, "ok": True},
                        {
                            "tool": "tavily_search",
                            "step": 1,
                            "ok": False,
                            "code": "tool_failed",
                        },
                        {
                            "tool": "tavily_extract",
                            "step": 2,
                            "ok": False,
                            "skipped": True,
                        },
                    ],
                },
            },
        }
        yield {"event": "on_chain_start", "name": "generate"}
        yield {
            "event": "on_chat_model_stream",
            "metadata": {"langgraph_node": "generate"},
            "data": {"chunk": _FakeChunk("partial")},
        }
        raise RuntimeError("private diagnostic")

    async def collect():
        return [
            event
            async for event in iter_agent_events(
                query="test", user_id="u1", history=[], run_id="run-2"
            )
        ]

    graph = MagicMock(astream_events=fake_stream)
    with (
        patch("app.services.agent_run.get_compiled_graph", return_value=graph),
        patch("app.services.agent_run.chat_turn_trace", return_value=_NullTrace()),
        patch("app.services.agent_run.flush_langfuse"),
    ):
        events = asyncio.run(collect())

    steps = [evt["data"] for evt in events if evt["event"] == "step_finished"]
    assert steps[0]["status"] == "partial"
    assert [item["status"] for item in steps[0]["tool_outcomes"]] == [
        "ok",
        "error",
        "skipped",
    ]
    assert steps[-1]["status"] == "error"
    assert events[-1]["event"] == "error"
    assert events[-1]["data"]["run_id"] == "run-2"
    assert "private diagnostic" not in repr(events)


def test_orchestrator_routes_direct_answer_through_generate():
    async def answer(_messages):
        yield _FakeChunk("Xin chào!")

    model = MagicMock()
    model.astream.side_effect = answer

    async def collect():
        return [
            event
            async for event in iter_agent_events(
                query="Chào!", user_id="u1", history=[]
            )
        ]

    with (
        patch(
            "agent.nodes.orchestrator.classify_choice",
            return_value=ChoiceResult("generate", 0.99),
        ),
        patch("agent.nodes.generate.get_chat_model", return_value=model),
        patch("app.services.agent_run.chat_turn_trace", return_value=_NullTrace()),
        patch("app.services.agent_run.flush_langfuse"),
    ):
        events = asyncio.run(collect())

    messages = [event for event in events if event["event"].startswith("message_")]
    assert [event["event"] for event in messages] == [
        "message_delta",
        "message_completed",
    ]
    assert messages[0]["data"]["delta"] == messages[1]["data"]["content"] == "Xin chào!"
    assert [step["name"] for step in messages[1]["data"]["steps"]] == [
        "orchestrator",
        "generate",
    ]
    assert [step["kind"] for step in messages[1]["data"]["steps"]] == [
        "route",
        "generate",
    ]
    model.astream.assert_called_once()


def test_tool_retry_is_reported_under_the_same_step_number():
    async def fake_stream(*_args, **_kwargs):
        for ok in (False, True):
            yield {"event": "on_chain_start", "name": "plan_execution"}
            entry = {"tool": "calc_evaluate", "step": 0, "ok": ok}
            yield {
                "event": "on_chain_end",
                "name": "plan_execution",
                "data": {
                    "output": {
                        "tool_results": [entry] if ok else [],
                        "tool_attempts": [entry],
                    }
                },
            }
        yield {
            "event": "on_chain_end",
            "name": "generate",
            "data": {"output": {"answer": "4"}},
        }

    async def collect():
        return [
            event
            async for event in iter_agent_events(query="2+2?", user_id="u1", history=[])
        ]

    with (
        patch(
            "app.services.agent_run.get_compiled_graph",
            return_value=MagicMock(astream_events=fake_stream),
        ),
        patch("app.services.agent_run.chat_turn_trace", return_value=_NullTrace()),
        patch("app.services.agent_run.flush_langfuse"),
    ):
        events = asyncio.run(collect())

    steps = events[-1]["data"]["steps"]
    attempts = [step["tool_outcomes"][0] for step in steps if "tool_outcomes" in step]
    assert [(item["step"], item["status"]) for item in attempts] == [
        (0, "error"),
        (0, "ok"),
    ]
