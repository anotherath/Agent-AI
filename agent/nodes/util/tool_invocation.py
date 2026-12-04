"""Helper tool_invocation — gọi tool + ghi ToolResult."""

from __future__ import annotations

import json
import logging
from typing import Any

from langchain_core.tools import BaseTool
from pydantic import BaseModel, ValidationError

from agent.errors import AgentError
from agent.models import get_chat_model
from agent.nodes.util.arg_resolution import StepReferenceError, resolve_args
from agent.nodes.util.run_budget import RunTimeout, charge_tool
from agent.nodes.util.structured_output import invoke_structured
from agent.prompts.tool_arguments import TOOL_ARGUMENTS_FILL_SYSTEM
from agent.state import ToolResult
from agent.tools.registry import get_tool

logger = logging.getLogger(__name__)


def tool_result_payload(raw: Any) -> dict[str, Any]:
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except json.JSONDecodeError:
            return {}
    return raw if isinstance(raw, dict) else {}


def tool_error_result(
    *,
    tool: str,
    args: dict[str, Any] | None,
    step: int,
    code: str,
    detail: str,
    skipped: bool = False,
    purpose: str = "",
) -> ToolResult:
    payload = {"code": code, "error": detail}
    if purpose:
        payload["purpose"] = purpose
    return {
        "step": step,
        "tool": tool,
        "args": args or {},
        "result": json.dumps(payload, ensure_ascii=False),
        "ok": False,
        "code": code,
        "skipped": skipped,
    }


def _fill_args_with_llm(tool: BaseTool, query: str) -> dict[str, Any]:
    schema = tool.args_schema
    if schema is None or not issubclass(schema, BaseModel):
        return {}
    llm = get_chat_model().with_structured_output(schema)
    filled = invoke_structured(
        llm,
        [
            {
                "role": "system",
                "content": TOOL_ARGUMENTS_FILL_SYSTEM.format(
                    tool_name=tool.name, tool_description=tool.description
                ),
            },
            {"role": "user", "content": query},
        ],
        lambda result: (
            result if isinstance(result, schema) else schema.model_validate(result)
        ),
    )
    return filled.model_dump()


def invoke_named_tool(
    *,
    tool_name: str,
    tool_args: dict[str, Any] | None,
    query: str,
    tool_results: list[ToolResult],
    step: int,
) -> ToolResult:
    args = tool_args or {}
    result = {"tool": tool_name, "step": step}
    try:
        tool = get_tool(tool_name)
    except KeyError:
        return tool_error_result(
            **result,
            args=args,
            code="unknown_tool",
            detail=f"Unknown tool: {tool_name}",
        )
    try:
        args = resolve_args(tool_args, tool_results)
    except StepReferenceError as exc:
        return tool_error_result(
            **result,
            args=args,
            code="tool_dependency_failed",
            detail=exc.args[0],
            skipped=True,
        )
    try:
        if not args:
            schema = tool.args_schema
            if (
                isinstance(schema, type)
                and issubclass(schema, BaseModel)
                and any(field.is_required() for field in schema.model_fields.values())
            ):
                args = _fill_args_with_llm(tool, query)
        charge_tool()
        raw = tool.invoke(args)
    except ValidationError:
        return tool_error_result(
            **result,
            args=args,
            code="invalid_tool_args",
            detail="Tham số tool không đúng schema.",
        )
    except RunTimeout:
        raise
    except AgentError as exc:
        return tool_error_result(**result, args=args, code=exc.code, detail=exc.detail)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Tool %s failed (%s)", tool_name, type(exc).__name__)
        return tool_error_result(
            **result,
            args=args,
            code="tool_failed",
            detail="Tool không thể hoàn thành phép gọi.",
        )

    payload = tool_result_payload(raw)
    entry: ToolResult = {
        "step": step,
        "tool": tool_name,
        "args": args,
        "result": raw,
        "ok": not payload.get("error"),
    }
    if not entry["ok"]:
        entry["code"] = payload.get("code") or "tool_failed"
    return entry


__all__ = ["invoke_named_tool"]
