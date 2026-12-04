"""Kiểm thử kiểm tra tên tool trong registry và khi gọi."""

import json
from unittest.mock import patch

from agent.nodes.util.tool_invocation import invoke_named_tool
from agent.nodes.util.tool_pick import pick_single_tool
from agent.tools.registry import resolve_tool_name


def test_resolve_tool_name_exact_only() -> None:
    assert resolve_tool_name("time_now") == "time_now"
    assert resolve_tool_name("get_current_time") is None
    assert resolve_tool_name("") is None
    assert resolve_tool_name(None) is None


def test_invoke_named_tool_soft_fail_unknown() -> None:
    entry = invoke_named_tool(
        tool_name="get_current_time",
        tool_args={},
        query="now?",
        tool_results=[],
        step=0,
    )
    assert entry["ok"] is False
    assert "Unknown tool" in json.loads(entry["result"])["error"]


def test_pick_single_tool_handles_none_structured_output() -> None:
    fake_llm = type(
        "Fake",
        (),
        {"invoke": staticmethod(lambda _msgs: None)},
    )()

    with patch(
        "agent.nodes.util.tool_pick.get_chat_model",
        return_value=type(
            "M",
            (),
            {"with_structured_output": staticmethod(lambda _schema: fake_llm)},
        )(),
    ):
        picked = pick_single_tool("mấy giờ?")

    assert picked.tool_name == ""
