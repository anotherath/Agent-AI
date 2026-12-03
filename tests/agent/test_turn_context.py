from datetime import UTC, datetime
from types import SimpleNamespace

from agent.graph import run_agent
from agent.tools.timeutil.time_now import time_now
from agent.tools.timeutil.time_shift import time_shift
from agent.turn_context import TurnContext, turn_context_scope


def test_graph_current_time_uses_snapshot_without_llm_or_tools(monkeypatch):
    monkeypatch.setattr("agent.nodes.generate.get_chat_model", lambda **_: None)
    now = datetime(2026, 12, 3, 17, 15, tzinfo=UTC)
    with turn_context_scope(TurnContext(now, now, "Asia/Ho_Chi_Minh")):
        result = run_agent("Bây giờ mấy giờ?")
    assert "00:15" in result["answer"]
    assert not result["tool_results"]


def test_graph_local_weather_calls_only_search(monkeypatch):
    from agent.tools.registry import get_tool_map

    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test-only")
    calls = []

    def search(**kwargs):
        calls.append(kwargs)
        return '{"results": []}'

    class FakeLLM:
        async def astream(self, messages):
            assert "Đà Nẵng" in messages[0]["content"]
            yield SimpleNamespace(content="Đã kiểm tra.")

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
    assert "2026-12-03" in calls[0]["query"]


def test_time_tools_keep_frozen_anchor_and_allow_explicit_timezone():
    now = datetime(2026, 12, 3, 17, 15, tzinfo=UTC)
    with turn_context_scope(TurnContext(now, now, "Asia/Ho_Chi_Minh")):
        assert "2026-12-04T00:15:00+07:00" in time_now()
        assert "2026-12-03T17:15:00+00:00" in time_now("UTC")
        assert "2026-12-05T00:15:00+07:00" in time_shift(days=1)
