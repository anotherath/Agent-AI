"""Contract ngữ cảnh lượt chat giữa UI và backend."""

from typing import Annotated, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

ContextID = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)
]
CityName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)
]


class BrowserLocation(BaseModel):
    source: Literal["browser"]
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    accuracy_m: float = Field(ge=0, allow_inf_nan=False)


class ManualLocation(BaseModel):
    """Accept updates from older UI builds so they can clear the retired value."""

    source: Literal["manual"]
    city: CityName


class ContextUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    update_id: ContextID
    timezone: str | None = Field(default=None, max_length=128)
    location: (
        Annotated[BrowserLocation | ManualLocation, Field(discriminator="source")]
        | None
    ) = None
    location_enabled: bool | None = None

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str | None) -> str | None:
        if value is not None:
            try:
                ZoneInfo(value)
            except (ZoneInfoNotFoundError, ValueError):
                raise ValueError("Múi giờ IANA không hợp lệ") from None
        return value

    @field_validator("location_enabled")
    @classmethod
    def validate_preference(cls, value: bool | None) -> bool:
        if value is None:
            raise ValueError("location_enabled phải là boolean")
        return value


class ContextRequest(BaseModel):
    browser_context_id: ContextID | None = None
    context_update: ContextUpdate | None = None

    @model_validator(mode="after")
    def require_browser_for_update(self):
        if self.context_update and self.browser_context_id is None:
            raise ValueError("context_update cần browser_context_id")
        return self


class NormalizedLocation(BaseModel):
    source: Literal["manual", "browser", "ip"]
    city: CityName | None = None
    region: str | None = None
    country_code: str | None = None


class ContextPreferences(BaseModel):
    location_enabled: bool


class ContextAck(ContextPreferences):
    update_id: ContextID
    timezone: str | None
    location: NormalizedLocation | None
