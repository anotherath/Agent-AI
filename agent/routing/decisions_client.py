"""Gọi câu hỏi Choice qua OpenRouter Decisions API."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass

import httpx
from dotenv import load_dotenv

from agent.llm_providers import MissingModelCredentialError
from agent.nodes.util.run_budget import call_timeout, charge_model

load_dotenv()

_DECISIONS_URL = "https://openrouter.ai/api/alpha/decisions"


@dataclass(frozen=True)
class ChoiceResult:
    choice: str
    confidence: float
    probabilities: dict[str, float]


def classify_choice(
    *,
    model: str,
    state: str | Mapping[str, object],
    question_id: str,
    instructions: str,
    criteria: Mapping[str, str],
) -> ChoiceResult | None:
    """Trả None khi API lỗi hoặc không có câu trả lời hợp lệ."""
    api_key = os.getenv("OPENROUTER_API_KEY", "").strip()
    if not api_key:
        raise MissingModelCredentialError(
            "Missing OPENROUTER_API_KEY for Decisions API."
        )

    charge_model()
    timeout = call_timeout("model")
    try:
        response = httpx.post(
            _DECISIONS_URL,
            headers={"Authorization": f"Bearer {api_key}"},
            json={
                "model": model,
                "state": state if isinstance(state, str) else dict(state),
                "questions": {
                    question_id: {
                        "type": "choice",
                        "instructions": instructions,
                        "criteria": dict(criteria),
                    },
                },
            },
            timeout=timeout,
        )
        response.raise_for_status()
        answer = response.json()["answers"][question_id]
        choice = answer["choice"]
        confidence = float(answer["confidence"])
        raw_probabilities = answer["probabilities"]
        if not isinstance(raw_probabilities, dict):
            return None
        probabilities = {
            name: float(value) for name, value in raw_probabilities.items()
        }
        if (
            answer["type"] == "choice"
            and choice in criteria
            and 0 <= confidence <= 1
            and probabilities.keys() == criteria.keys()
            and all(0 <= value <= 1 for value in probabilities.values())
        ):
            return ChoiceResult(choice, confidence, probabilities)
    except (httpx.HTTPError, KeyError, TypeError, ValueError, OverflowError):
        return None
    return None


__all__ = ["ChoiceResult", "classify_choice"]
