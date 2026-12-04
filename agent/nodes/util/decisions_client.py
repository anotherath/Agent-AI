"""Gọi câu hỏi Choice qua OpenRouter Decisions API."""

import logging
import os
from dataclasses import dataclass
from typing import Any

import httpx

from agent.config import get_decision_timeout
from agent.nodes.util.run_budget import call_timeout, charge_model

logger = logging.getLogger(__name__)
_DECISIONS_URL = "https://openrouter.ai/api/alpha/decisions"


@dataclass(frozen=True)
class ChoiceResult:
    choice: str
    confidence: float


def classify_choice(
    *,
    model: str,
    state: dict[str, Any],
    question_id: str,
    instructions: str,
    criteria: dict[str, str],
) -> ChoiceResult | None:
    api_key = os.getenv("OPENROUTER_API_KEY", "").strip()
    if not api_key:
        return None

    charge_model()
    try:
        response = httpx.post(
            _DECISIONS_URL,
            headers={"Authorization": f"Bearer {api_key}"},
            json={
                "model": model,
                "state": state,
                "questions": {
                    question_id: {
                        "type": "choice",
                        "instructions": instructions,
                        "criteria": criteria,
                    },
                },
            },
            timeout=min(call_timeout("model"), get_decision_timeout()),
        )
        response.raise_for_status()
        answer = response.json()["answers"][question_id]
        choice, confidence = answer["choice"], answer["confidence"]
        if (
            answer["type"] == "choice"
            and isinstance(choice, str)
            and choice in criteria
            and type(confidence) in (int, float)
            and 0 <= confidence <= 1
        ):
            return ChoiceResult(choice, confidence)
    except (httpx.HTTPError, KeyError, TypeError, ValueError) as exc:
        logger.info("OpenRouter Decisions fallback (%s)", type(exc).__name__)
    return None
