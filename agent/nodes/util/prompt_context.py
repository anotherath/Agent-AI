"""Giới hạn dữ liệu sao chép vào prompt, giữ state tool đầy đủ."""

import json

from agent.state import AgentState, ToolResult


def execution_evidence(state: AgentState) -> list[ToolResult]:
    """Kèm lỗi đang chờ thay bước mà không thay đổi chỉ số tham chiếu."""
    results = state.get("tool_results") or []
    failure = state.get("failed_tool")
    return [*results, failure] if failure is not None else results


def _clip(text: str, limit: int, *, tail: bool = False) -> str:
    # Giới hạn byte là cận trên bảo thủ cho tokenizer tách theo byte.
    raw = text.encode()
    if len(raw) <= limit:
        return text
    if tail:
        return (
            "…" + raw[-max(0, limit - 3) :].decode(errors="ignore") if limit > 3 else ""
        )
    return raw[: max(0, limit - 3)].decode(errors="ignore") + (
        "…" if limit >= 3 else ""
    )


def recent_history(messages: list | None, limit: int = 2000) -> list[dict[str, str]]:
    result = []
    for message in reversed(messages or []):
        if not isinstance(message, dict):
            continue
        role = message.get("role")
        if role not in ("user", "assistant", "system"):
            continue
        content = str(message.get("content") or "")
        # Reserve room for both members of the most recent exchange.
        content = _clip(content, min(limit - 24, 800), tail=True)
        if not content:
            break
        result.append({"role": role, "content": content})
        limit -= len(content.encode()) + 24
    return list(reversed(result))


def evidence(results: list, limit: int = 4000) -> str:
    packed = []
    for result in reversed(results):
        if not isinstance(result, dict) or limit < 64:
            continue
        row = {
            key: result[key] for key in ("step", "tool", "ok", "code") if key in result
        }
        raw = result.get("result", "")
        if not isinstance(raw, str):
            raw = json.dumps(raw, ensure_ascii=False, default=str)
        row["result"] = _clip(raw, min(2000, limit - 64))
        size = len(json.dumps(row, ensure_ascii=False, default=str).encode()) + 2
        if size <= limit:
            packed.append(row)
            limit -= size
    return json.dumps(list(reversed(packed)), ensure_ascii=False)
