from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import Mock

from agent.graph import run_agent
from agent.nodes.util.decisions_client import ChoiceResult
from agent.tools.timeutil.time_now import time_now
from agent.tools.timeutil.time_shift import time_shift
from agent.turn_context import TurnContext, turn_context_scope


def test_orchestrator_current_time_uses_snapshot_without_tools(monkeypatch):
    def decide(**kwargs):
        assert "2026-12-04T00:15:00+07:00" in kwargs["state"]["turn_context"]
        return ChoiceResult("generate", 0.98)

    async def generate(messages):
        assert "2026-12-04T00:15:00+07:00" in messages[0]["content"]
        yield SimpleNamespace(content="Bây giờ là 00:15.")

    monkeypatch.setattr("agent.nodes.orchestrator.classify_choice", decide)
    monkeypatch.setattr(
        "agent.nodes.generate.get_chat_model",
        lambda **_: SimpleNamespace(astream=generate),
    )
    now = datetime(2026, 12, 3, 17, 15, tzinfo=UTC)
    with turn_context_scope(TurnContext(now, now, "Asia/Ho_Chi_Minh")):
        result = run_agent("Bây giờ mấy giờ?")
    assert "00:15" in result["answer"]
    assert not result["tool_results"]


def test_graph_local_weather_calls_only_search(monkeypatch):
    from agent.tools.registry import get_tool_map

    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test-only")
    monkeypatch.setattr(
        "agent.nodes.orchestrator.classify_choice",
        lambda **_: ChoiceResult("plan", 0.99),
    )
    calls = []

    def search(**kwargs):
        calls.append(kwargs)
        return '{"results": []}'

    class FakeLLM:
        async def astream(self, messages):
            assert "Đà Nẵng" in messages[0]["content"]
            yield SimpleNamespace(content="Đã kiểm tra.")

    def plan_weather(messages):
        assert "Đà Nẵng" in messages[0]["content"]
        assert '"message_local_date": "2026-12-03"' in messages[0]["content"]
        return {
            "reason": "Cần lấy dự báo thời tiết.",
            "steps": [
                {
                    "tool_name": "tavily_search",
                    "tool_args": {"query": "Thời tiết tối 2026-12-03 Đà Nẵng"},
                }
            ],
        }

    planner = Mock()
    planner.with_structured_output.return_value.invoke.side_effect = plan_weather
    review = Mock()
    review.with_structured_output.return_value.invoke.return_value = {
        "next": "generate",
        "reason": "Đã tra cứu xong.",
    }
    monkeypatch.setattr("agent.nodes.planner.get_chat_model", lambda **_: planner)
    monkeypatch.setattr("agent.nodes.gather_review.get_chat_model", lambda **_: review)
    monkeypatch.setattr("agent.nodes.generate.get_chat_model", lambda **_: FakeLLM())
    now = datetime(2026, 12, 3, 17, 15, tzinfo=UTC)
    with turn_context_scope(
        TurnContext(
            message_at=datetime(2026, 12, 3, 16, 59, tzinfo=UTC),
            now_at=now,
            timezone="Asia/Ho_Chi_Minh",
            location={"source": "browser", "city": "Đà Nẵng"},
        )
    ):
        tools = get_tool_map()
        assert "time_now" not in tools
        monkeypatch.setattr(tools["tavily_search"], "func", search)
        result = run_agent("Tối nay ở đây có mưa không?")
    assert [entry["tool"] for entry in result["tool_results"]] == ["tavily_search"]
    assert len(calls) == 1
    review.with_structured_output.return_value.invoke.assert_called_once()
    assert "2026-12-03" in calls[0]["query"]


def test_time_tools_keep_frozen_anchor_and_allow_explicit_timezone():
    now = datetime(2026, 12, 3, 17, 15, tzinfo=UTC)
    with turn_context_scope(TurnContext(now, now, "Asia/Ho_Chi_Minh")):
        assert "2026-12-04T00:15:00+07:00" in time_now()
        assert "2026-12-03T17:15:00+00:00" in time_now("UTC")
        assert "2026-12-05T00:15:00+07:00" in time_shift(days=1)
