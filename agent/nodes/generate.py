"""Node generate — LLM tổng hợp answer (async stream để SSE không bị block)."""

from __future__ import annotations

import asyncio
import json
from typing import Any

from openai import APIError

from agent.errors import ModelProviderError
from agent.models import get_chat_model, resolve_generate_max_tokens
from agent.nodes.util.prompt_context import evidence, execution_evidence, recent_history
from agent.nodes.util.run_budget import call_timeout, charge_model
from agent.prompts.generate import (
    GENERATE_FAILED_STEPS_SYSTEM,
    GENERATE_SYSTEM,
    GENERATE_USER,
    GENERATE_WEB_UNAVAILABLE_SYSTEM,
)
from agent.state import AgentState
from agent.tools.registry import known_tool_names
from agent.turn_context import turn_context_hint


def _chunk_text(chunk: Any) -> str:
    content = getattr(chunk, "content", None)
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                parts.append(str(block.get("text", "")))
            else:
                parts.append(str(block))
        return "".join(parts)
    if content is None:
        return ""
    return str(content)


def build_generate_messages(
    state: AgentState,
    *,
    max_tokens: int,
) -> list[dict[str, str]]:
    query = state.get("query") or ""
    tool_results = execution_evidence(state)
    documents = state.get("documents") or []
    user = GENERATE_USER.format(
        query=query,
        tool_results=evidence(tool_results),
        documents=json.dumps(documents, ensure_ascii=False, default=str),
    )
    system = GENERATE_SYSTEM.format(max_tokens=max_tokens) + turn_context_hint()
    if any(result.get("ok") is False for result in tool_results):
        system += GENERATE_FAILED_STEPS_SYSTEM
    if "tavily_search" not in known_tool_names():
        system += GENERATE_WEB_UNAVAILABLE_SYSTEM
    messages: list[dict[str, str]] = [
        {
            "role": "system",
            "content": system,
        },
    ]
    messages.extend(recent_history(state.get("messages"), 6000))
    messages.append({"role": "user", "content": user})
    return messages


async def generate_node(state: AgentState) -> dict[str, Any]:
    """Async để astream_events/SSE yield từng token, không block event loop."""
    if state.get("answer"):
        return {"answer": state["answer"]}
    charge_model()
    max_tokens = resolve_generate_max_tokens()
    llm = get_chat_model(max_tokens=max_tokens)
    messages = build_generate_messages(state, max_tokens=max_tokens)
    parts: list[str] = []
    try:
        async with asyncio.timeout(call_timeout("model")):
            async for chunk in llm.astream(messages):
                text = _chunk_text(chunk)
                if text:
                    parts.append(text)
    except (APIError, TimeoutError) as exc:
        raise ModelProviderError() from exc
    return {"answer": "".join(parts).strip()}
