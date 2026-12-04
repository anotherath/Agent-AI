"""Chọn tên tool và tham số khi sửa một bước của plan."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, create_model

from agent.errors import ModelOutputError
from agent.models import get_chat_model
from agent.nodes.util.prompt_context import recent_history
from agent.nodes.util.structured_output import invoke_structured
from agent.prompts.tool_pick import TOOL_PICK_SYSTEM
from agent.state import ToolPick
from agent.tools.registry import (
    known_tool_names_sorted,
    resolve_tool_name,
    tool_catalog_text,
)
from agent.turn_context import turn_context_hint


def pick_single_tool(query: str, messages: list | None = None) -> ToolPick:
    names = tuple(known_tool_names_sorted())
    if not names:
        return ToolPick()
    name_type = Literal[*names]  # type: ignore[valid-type]
    schema = create_model(
        "ReplacementTool",
        tool_name=(name_type, ...),
        tool_args=(dict[str, Any], Field(default_factory=dict)),
        __base__=ToolPick,
    )
    model = get_chat_model().with_structured_output(schema)
    chat = [
        {
            "role": "system",
            "content": TOOL_PICK_SYSTEM.format(
                tool_catalog=tool_catalog_text(),
                turn_context=turn_context_hint(),
            ),
        },
        *recent_history(messages),
        {"role": "user", "content": query},
    ]

    def parse(result: Any) -> ToolPick:
        if isinstance(result, BaseModel):
            result = result.model_dump()
        pick = ToolPick.model_validate(result)
        name = resolve_tool_name(pick.tool_name)
        if name is None:
            raise ValueError("Tên tool nằm ngoài registry.")
        return pick.model_copy(update={"tool_name": name})

    try:
        return invoke_structured(model, chat, parse)
    except ModelOutputError:
        return ToolPick()
