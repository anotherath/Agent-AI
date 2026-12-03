"""Chuẩn hóa lỗi khi gọi LLM và đọc structured output."""

from collections.abc import Callable
from typing import Any, TypeVar

from langchain_core.exceptions import OutputParserException
from openai import APIError
from pydantic import ValidationError

from agent.errors import ModelOutputError, ModelProviderError
from agent.nodes.util.run_budget import charge_model

T = TypeVar("T")


def invoke_structured(
    runnable: Any, messages: list[dict[str, str]], parse: Callable[[Any], T]
) -> T:
    charge_model()
    try:
        result = runnable.invoke(messages)
    except APIError as exc:
        raise ModelProviderError() from exc
    except (OutputParserException, ValidationError) as exc:
        raise ModelOutputError() from exc
    try:
        return parse(result)
    except (OutputParserException, ValidationError, ValueError) as exc:
        raise ModelOutputError() from exc
