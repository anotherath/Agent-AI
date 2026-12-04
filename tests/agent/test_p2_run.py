"""Kiểm thử plan, chọn lại tool và vòng review trên graph đã biên dịch."""

import asyncio
import json
from time import monotonic
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from agent.graph import run_agent
from agent.nodes.util.decisions_client import ChoiceResult
from agent.nodes.util.prompt_context import evidence, recent_history
from agent.nodes.util.run_budget import (
    RunBudget,
    RunTimeout,
    budget_scope,
    invoke_with_deadline,
)
from agent.state import ToolPick, initial_state
from agent.tools.calc.calc_solve import _solve
from agent.tools.registry import get_tool


def _plan(*steps):
    return {"reason": "Cần dữ liệu từ tool.", "steps": list(steps)}


@pytest.fixture(autouse=True)
def _decider_routes_to_plan(monkeypatch):
    monkeypatch.setattr(
        "agent.nodes.orchestrator.classify_choice",
        lambda **_: ChoiceResult("plan", 0.99),
    )


def _model(monkeypatch, node, outputs):
    client = Mock()
    invoke = client.with_structured_output.return_value.invoke
    invoke.side_effect = outputs
    monkeypatch.setattr(f"agent.nodes.{node}.get_chat_model", lambda **_: client)
    return invoke


def _generation(monkeypatch):
    prompts = []

    async def generate(messages):
        prompts.extend(messages)
        yield SimpleNamespace(content="Đã hoàn thành.")

    monkeypatch.setattr(
        "agent.nodes.generate.get_chat_model",
        lambda **_: SimpleNamespace(astream=generate),
    )
    return prompts


@pytest.mark.parametrize("retries,recovers", [(0, False), (1, False), (1, True)])
def test_retry_pauses_execution_and_keeps_step_references(
    monkeypatch, retries, recovers
):
    monkeypatch.setenv("TOOL_RESELECT_MAX_RETRIES", str(retries))
    original = {"tool_name": "calc_evaluate", "tool_args": {"expression": "bad"}}
    adjusted = {"tool_name": "calc_evaluate", "tool_args": {"expression": "2+2"}}
    prefix = {"tool_name": "calc_evaluate", "tool_args": {"expression": "1+1"}}
    dependent = {
        "tool_name": "calc_evaluate",
        "tool_args": {"expression": "$step0.value+$step1.value"},
    }
    planner = _model(
        monkeypatch, "planner", [_plan(prefix, original, dependent), _plan(adjusted)]
    )
    review = _model(
        monkeypatch,
        "gather_review",
        ([{"next": "plan", "reason": "Thay bước tính lỗi."}] if retries else [])
        + [{"next": "generate", "reason": "Có thể trả lời với dữ kiện hiện có."}],
    )
    prompts = _generation(monkeypatch)
    calls = []

    def calc(expression, **_):
        calls.append(expression)
        if expression == "bad" or (expression == "2+2" and not recovers):
            return {"error": "Giá trị nguồn bị lỗi.", "code": "calculator_failed"}
        return {"value": {"1+1": 2, "2+2": 4, "2+4": 6}[expression]}

    monkeypatch.setattr(get_tool("calc_evaluate"), "func", calc)
    state = run_agent("Tính tổng")
    assert state["answer"] == "Đã hoàn thành."
    assert planner.call_count == retries + 1
    assert review.call_count == retries + 1
    assert "calculator_failed" in review.call_args_list[0].args[0][-1]["content"]
    assert state["tool_results"][0]["ok"]
    expected = ["1+1", "bad"] + (["2+2"] if retries else [])
    if retries:
        prompt = planner.call_args.args[0][-1]["content"]
        assert "calculator_failed" in prompt and '"expression": "bad"' in prompt
    if recovers:
        assert calls == expected + ["2+4"]
        assert [row["step"] for row in state["tool_results"]] == [0, 1, 2]
        assert all(row["ok"] for row in state["tool_results"])
    else:
        assert calls == expected
        assert len(state["tool_results"]) == 2
        assert not state["tool_results"][1]["ok"]
        assert "chưa thể xác minh" in prompts[0]["content"]


def test_supplemental_single_step_and_review_limit(monkeypatch):
    step = {"tool_name": "time_now"}
    planner = _model(monkeypatch, "planner", [_plan(step)] * 10)
    review = _model(
        monkeypatch,
        "gather_review",
        [
            {"next": "plan", "reason": "Cần thêm dữ liệu."},
        ]
        * 9,
    )
    _generation(monkeypatch)
    monkeypatch.setattr(get_tool("time_now"), "func", lambda **_: {"time": "12:00"})
    with budget_scope() as budget:
        state = run_agent("Thu thập dữ liệu", max_review_loops=9)
    assert state["answer"] == "Đã hoàn thành."
    assert planner.call_count == 10
    assert review.call_count == state["review_count"] == 9
    assert "Cần thêm dữ liệu." in planner.call_args.args[0][-1]["content"]
    assert [row["step"] for row in state["tool_results"]] == list(range(10))
    assert budget.model_calls == 20
    assert budget.tool_calls == 10


def test_review_can_stop_with_pending_execution_error(monkeypatch):
    monkeypatch.setenv("TOOL_RESELECT_MAX_RETRIES", "1")
    step = {"tool_name": "calc_evaluate", "tool_args": {"expression": "bad"}}
    planner = _model(monkeypatch, "planner", [_plan(step)])
    review = _model(
        monkeypatch, "gather_review", [{"next": "generate", "reason": "Nêu giới hạn."}]
    )
    prompts = _generation(monkeypatch)
    monkeypatch.setattr(
        get_tool("calc_evaluate"), "func", lambda **_: {"error": "Không tính được"}
    )

    out = run_agent("Tính tổng")
    assert out["answer"] == "Đã hoàn thành."
    assert out["review"].next == "generate"
    planner.assert_called_once()
    review.assert_called_once()
    assert "Không tính được" in prompts[-1]["content"]


def test_graph_repairs_tool_name_and_args_before_execution(monkeypatch):
    _model(
        monkeypatch,
        "planner",
        [_plan({"tool_name": "calculator", "tool_args": {"input": "2+2"}})],
    )
    _model(monkeypatch, "gather_review", [{"next": "generate", "reason": "Đã tính."}])
    _generation(monkeypatch)
    monkeypatch.setattr(
        get_tool("calc_evaluate"), "func", lambda expression, **_: {"expr": expression}
    )

    with (
        patch(
            "agent.nodes.plan_execution.pick_single_tool",
            return_value=ToolPick(tool_name="calc_evaluate"),
        ) as pick,
        patch(
            "agent.nodes.plan_execution.rematch_step_args",
            return_value={"expression": "2+2"},
        ) as repair,
    ):
        out = run_agent("Tính 2+2")

    pick.assert_called_once()
    repair.assert_called_once()
    assert out["tool_results"][0]["ok"]
    assert out["tool_results"][0]["args"] == {"expression": "2+2"}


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
    llm.with_structured_output.return_value.invoke.return_value = _plan(
        *({"tool_name": "time_now"} for _ in range(12))
    )
    monkeypatch.setattr("agent.nodes.planner.get_chat_model", lambda **_: llm)

    assert len(planner_node(initial_state("Mấy giờ rồi?"))["plan"]) == 3
