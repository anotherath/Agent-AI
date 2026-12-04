"""LLM catalog API schemas (FE list / pick model)."""

from __future__ import annotations

from pydantic import BaseModel, Field

from agent.reasoning import ReasoningOptions


class ModelOut(ReasoningOptions):
    id: str = Field(description="Catalog id: provider:model")
    provider: str
    provider_label: str
    label: str
    is_default: bool = False
    available: bool = Field(description="Server đã cấu hình credential cho model")


class ModelListOut(BaseModel):
    items: list[ModelOut]
    default: str


__all__ = ["ModelOut", "ModelListOut"]
