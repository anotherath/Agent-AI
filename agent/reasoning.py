"""Cấu hình suy luận của một lượt chat OpenRouter."""

from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StrictBool, model_validator

ReasoningEffort = Literal["none", "minimal", "low", "medium", "high", "xhigh", "max"]


class Reasoning(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    effort: ReasoningEffort | None = Field(default=None, exclude_if=lambda v: v is None)
    enabled: bool | None = Field(default=None, exclude_if=lambda v: v is None)
    max_tokens: int | None = Field(default=None, gt=0, exclude_if=lambda v: v is None)

    @model_validator(mode="after")
    def validate_choice(self) -> Self:
        if len(self.model_fields_set) != 1 or not self.model_dump():
            raise ValueError("Chọn đúng một trong effort, enabled hoặc max_tokens.")
        return self


class ReasoningOptions(BaseModel):
    model_config = ConfigDict(frozen=True)

    supported_efforts: tuple[ReasoningEffort, ...] = ()
    supports_reasoning_toggle: StrictBool = False
    supports_reasoning_budget: StrictBool = False
    max_completion_tokens: int | None = Field(default=None, gt=1)
    default_reasoning: Reasoning | None = None
    suggested_reasoning_budget: int | None = Field(default=None, gt=0, strict=True)

    @model_validator(mode="after")
    def validate_suggested_budget(self) -> Self:
        budget = self.suggested_reasoning_budget
        if budget is not None and not self.accepts(Reasoning(max_tokens=budget)):
            raise ValueError("suggested_reasoning_budget exceeds model capabilities")
        return self

    def accepts(self, reasoning: Reasoning) -> bool:
        if reasoning.effort is not None:
            return reasoning.effort in self.supported_efforts
        if reasoning.enabled is not None:
            return self.supports_reasoning_toggle
        return (
            self.supports_reasoning_budget
            and reasoning.max_tokens is not None
            and (
                self.max_completion_tokens is None
                or reasoning.max_tokens < self.max_completion_tokens
            )
        )
