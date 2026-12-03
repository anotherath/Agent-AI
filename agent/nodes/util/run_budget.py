"""Giới hạn dùng chung cho toàn bộ lượt chạy."""

import asyncio
import os
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from threading import Lock
from time import monotonic

from agent.errors import AgentError


class RunTimeout(AgentError):
    code = "run_timeout"
    detail = "Lượt chạy vượt quá thời gian cho phép."


class BudgetExhausted(AgentError):
    code = "run_budget_exhausted"
    detail = "Lượt chạy đã dùng hết số lần gọi cho phép."


def _limit(name: str, default: int, minimum: int = 1) -> int:
    return max(minimum, int(os.getenv(name, str(default))))


def plan_limit() -> int:
    return _limit("AGENT_MAX_PLAN_STEPS", 6)


@dataclass
class RunBudget:
    deadline: float = field(
        default_factory=lambda: monotonic() + _limit("AGENT_RUN_TIMEOUT", 90)
    )
    model_limit: int = field(default_factory=lambda: _limit("AGENT_MAX_MODEL_CALLS", 6))
    tool_limit: int = field(default_factory=lambda: _limit("AGENT_MAX_TOOL_CALLS", 6))
    model_time: int = field(default_factory=lambda: _limit("AGENT_MODEL_TIMEOUT", 30))
    tool_time: int = field(default_factory=lambda: _limit("AGENT_TOOL_TIMEOUT", 12))
    model_calls: int = 0
    tool_calls: int = 0
    lock: Lock = field(default_factory=Lock, repr=False)

    def remaining(self) -> float:
        return max(0, self.deadline - monotonic())

    def exhausted(self) -> bool:
        return (
            self.model_calls >= self.model_limit - 1
            or self.tool_calls >= self.tool_limit
        )

    def charge(self, kind: str, *, final: bool = False) -> None:
        with self.lock:
            if self.remaining() <= 0:
                raise RunTimeout()
            if kind == "model":
                call_limit = self.model_limit if final else self.model_limit - 1
                if self.model_calls >= call_limit:
                    raise BudgetExhausted()
                self.model_calls += 1
            else:
                if self.tool_calls >= self.tool_limit:
                    raise BudgetExhausted()
                self.tool_calls += 1


active_budget: ContextVar[RunBudget | None] = ContextVar("active_budget", default=None)


@contextmanager
def budget_scope():
    budget = active_budget.get() or RunBudget()
    token = active_budget.set(budget)
    try:
        yield budget
    finally:
        active_budget.reset(token)


def charge_model(*, final: bool = False) -> None:
    if budget := active_budget.get():
        budget.charge("model", final=final)


def charge_tool() -> None:
    if budget := active_budget.get():
        budget.charge("tool")


def call_timeout(kind: str) -> float:
    budget = active_budget.get()
    if budget is None:
        return (
            _limit("AGENT_MODEL_TIMEOUT", 30)
            if kind == "model"
            else _limit("AGENT_TOOL_TIMEOUT", 12)
        )
    limit = budget.model_time if kind == "model" else budget.tool_time
    # Bucket timeout values to keep the LLM client cache bounded.
    return max(0.1, min(limit, int(budget.remaining())))


async def invoke_with_deadline(graph, state, budget):
    try:
        async with asyncio.timeout(budget.remaining()):
            return await graph.ainvoke(state)
    except TimeoutError as exc:
        raise RunTimeout() from exc
