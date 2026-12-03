"""Rematch từng bước plan: tên tool / args / $stepN / placeholder giả."""

from __future__ import annotations

import json
import re
from typing import Any

from langchain_core.tools import BaseTool
from pydantic import BaseModel, ValidationError

from agent.errors import ModelOutputError
from agent.models import get_chat_model
from agent.nodes.util.arg_resolution import resolve_args
from agent.nodes.util.structured_output import invoke_structured
from agent.state import PlanStep, ToolResult
from agent.tools.registry import get_tool, resolve_tool_name, tool_result_paths_text

# Jinja/template: {{var}} ; hoặc {var} / {17 ngày trước} — không phải $stepN.
_FAKE_DOUBLE_BRACE = re.compile(r"\{\{[^{}]{1,80}\}\}")
_FAKE_SINGLE_BRACE = re.compile(r"\{(?!\$step)[^{}]{1,80}\}")


def _walk_strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        out: list[str] = []
        for v in value.values():
            out.extend(_walk_strings(v))
        return out
    if isinstance(value, list):
        out = []
        for v in value:
            out.extend(_walk_strings(v))
        return out
    return []


def has_fake_placeholder(tool_args: dict[str, Any] | None) -> bool:
    for text in _walk_strings(tool_args or {}):
        if _FAKE_DOUBLE_BRACE.search(text) or _FAKE_SINGLE_BRACE.search(text):
            return True
    return False


def missing_required_fields(tool: BaseTool, args: dict[str, Any]) -> list[str]:
    schema = tool.args_schema
    if schema is None or not issubclass(schema, BaseModel):
        return []
    missing: list[str] = []
    for name, field in schema.model_fields.items():
        if field.is_required() and name not in args:
            missing.append(name)
    return missing


def precheck_step_args(
    *,
    tool_name: str,
    tool_args: dict[str, Any] | None,
    tool_results: list[ToolResult],
) -> str | None:
    """Trả về lý do lỗi args (sửa tại chỗ); None nếu tạm ổn để invoke."""
    resolved = resolve_args(tool_args, tool_results)
    if has_fake_placeholder(tool_args):
        return (
            "tool_args chứa placeholder giả kiểu `{{var}}` / `{...}` "
            "(cấm; phải dùng literal hoặc `$stepN.path`)."
        )
    try:
        tool = get_tool(tool_name)
    except KeyError as exc:
        return str(exc)
    missing = missing_required_fields(tool, resolved or {})
    if missing:
        return f"Thiếu field bắt buộc: {', '.join(missing)}"
    schema = tool.args_schema
    if schema is not None and issubclass(schema, BaseModel) and resolved is not None:
        try:
            schema.model_validate(resolved)
        except ValidationError:
            return "Args không khớp schema"
    return None


def rematch_step_pick(
    *,
    query: str,
    step: PlanStep,
    messages: list | None,
    pick_single_tool,
) -> tuple[str | None, dict[str, Any]]:
    """Rematch khi thiếu/sai tool_name (dùng pick_single_tool)."""
    purpose = (step.purpose or "").strip()
    pick_query = f"{query}\nBước cần làm: {purpose}" if purpose else query
    # Plan rematch: không cho no_tool (sentinel chỉ dành cho tool_select).
    picked = pick_single_tool(pick_query, messages, allow_no_tool=False)
    resolved = resolve_tool_name(picked.tool_name)
    args = picked.tool_args if picked.tool_args else (step.tool_args or {})
    return resolved, args or {}


def rematch_step_args(
    *,
    query: str,
    step: PlanStep,
    tool_name: str,
    previous_args: dict[str, Any] | None,
    tool_results: list[ToolResult],
    error: str,
) -> dict[str, Any]:
    """LLM điền lại tool_args đúng schema + $stepN từ kết quả bước trước."""
    try:
        tool = get_tool(tool_name)
    except KeyError:
        return previous_args or {}

    schema = tool.args_schema
    if schema is None or not issubclass(schema, BaseModel):
        return previous_args or {}

    purpose = (step.purpose or "").strip() or "(không có)"
    llm = get_chat_model().with_structured_output(schema)
    system = (
        f"Bạn sửa args cho tool `{tool_name}` trong multi-step plan.\n"
        f"Mô tả tool: {tool.description}\n"
        "Quy tắc:\n"
        "- Điền đủ field bắt buộc đúng schema.\n"
        "- Tham chiếu bước trước bằng `$stepN.path` (N từ 0) "
        "hoặc dùng tham chiếu trong chuỗi.\n"
        "- CẤM placeholder giả như `{{today_date}}` hoặc `{17 ngày trước}`.\n"
        "- Với calc: lấy số từ tool_results hoặc dùng tham chiếu đến bước thành công.\n"
        "- Không trả lời user; chỉ điền args.\n\n"
        f"Path kết quả tools:\n{tool_result_paths_text()}"
    )
    previous = json.dumps(previous_args or {}, ensure_ascii=False, default=str)
    results = json.dumps(tool_results, ensure_ascii=False, default=str)
    user = (
        f"Query: {query}\n"
        f"Purpose bước: {purpose}\n"
        f"Args trước: {previous}\n"
        f"Lỗi: {error}\n"
        f"Tool results hiện có: {results}"
    )
    try:
        filled = invoke_structured(
            llm,
            [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            lambda result: (
                result if isinstance(result, schema) else schema.model_validate(result)
            ),
        )
    except ModelOutputError:
        return previous_args or {}

    return filled.model_dump()


__all__ = [
    "has_fake_placeholder",
    "missing_required_fields",
    "precheck_step_args",
    "rematch_step_pick",
    "rematch_step_args",
]
