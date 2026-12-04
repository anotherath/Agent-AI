"""Dự báo thời tiết bằng API công cộng Open-Meteo."""

from __future__ import annotations

import json
import logging
from datetime import date as CalendarDate
from datetime import datetime
from typing import Annotated, Any, Self
from zoneinfo import ZoneInfo

import httpx
from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field, StringConstraints, model_validator

from agent.nodes.util.run_budget import call_timeout
from agent.tools.weather.descriptions import (
    OPEN_METEO_FORECAST,
    OPEN_METEO_FORECAST_COUNTRY_CODE,
    OPEN_METEO_FORECAST_DATE,
    OPEN_METEO_FORECAST_DAYS,
    OPEN_METEO_FORECAST_HOUR,
    OPEN_METEO_FORECAST_LOCATION,
)

logger = logging.getLogger(__name__)
GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
SOURCE = {"source": "Open-Meteo", "url": "https://open-meteo.com/"}
DAILY_FIELDS = {
    "temperature_2m_min": "min_c",
    "temperature_2m_max": "max_c",
    "precipitation_probability_max": "max_precip_pct",
    "precipitation_sum": "precip_mm",
    "wind_speed_10m_max": "max_wind_kmh",
    "weather_code": "weather_code",
}
HOURLY_FIELDS = {
    "temperature_2m": "temp_c",
    "precipitation_probability": "precip_pct",
    "precipitation": "precip_mm",
    "wind_speed_10m": "wind_kmh",
    "weather_code": "weather_code",
}
CURRENT_FIELDS = {
    key: value
    for key, value in HOURLY_FIELDS.items()
    if key not in ("precipitation_probability", "precipitation")
}


class ForecastInput(BaseModel):
    location: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=2, max_length=120)
    ] = Field(description=OPEN_METEO_FORECAST_LOCATION)
    country_code: (
        Annotated[
            str, StringConstraints(strip_whitespace=True, pattern=r"^[A-Za-z]{2}$")
        ]
        | None
    ) = Field(default=None, description=OPEN_METEO_FORECAST_COUNTRY_CODE)
    days: int = Field(default=3, ge=1, le=7, description=OPEN_METEO_FORECAST_DAYS)
    date: Annotated[str, StringConstraints(pattern=r"^\d{4}-\d{2}-\d{2}$")] | None = (
        Field(default=None, description=OPEN_METEO_FORECAST_DATE)
    )
    hour: int | None = Field(
        default=None, ge=0, le=23, description=OPEN_METEO_FORECAST_HOUR
    )

    @model_validator(mode="after")
    def validate_date_and_hour(self) -> Self:
        if self.date is not None:
            CalendarDate.fromisoformat(self.date)
        if self.hour is not None and self.date is None:
            raise ValueError("Cần có date khi chọn hour.")
        return self


def _get_json(url: str, params: dict[str, Any]) -> dict[str, Any]:
    response = httpx.get(url, params=params, timeout=call_timeout("tool"))
    response.raise_for_status()
    data = response.json()
    if not isinstance(data, dict) or data.get("error"):
        raise ValueError("Invalid Open-Meteo response")
    return data


def _forecast_rows(
    series: dict[str, list], fields: dict[str, str], time_key: str
) -> list[dict[str, Any]]:
    return [
        {
            time_key: timestamp,
            **{label: series[field][index] for field, label in fields.items()},
        }
        for index, timestamp in enumerate(series["time"])
    ]


def open_meteo_forecast(
    location: str,
    country_code: str | None = None,
    days: int = 3,
    date: str | None = None,
    hour: int | None = None,
) -> str:
    payload: dict[str, Any] = dict(SOURCE)
    try:
        search = {"name": location, "count": 1, "language": "vi"}
        if country_code:
            search["countryCode"] = country_code.upper()
        places = _get_json(GEOCODING_URL, search).get("results", [])
        if not places:
            return json.dumps(
                {
                    **payload,
                    "error": "Không tìm thấy địa điểm.",
                    "code": "location_not_found",
                },
                ensure_ascii=False,
            )

        place = places[0]
        payload["location"] = {
            key: place[key]
            for key in (
                "name",
                "admin1",
                "country",
                "country_code",
                "latitude",
                "longitude",
            )
            if key in place
        }
        if date is not None:
            today = datetime.now(ZoneInfo(place["timezone"])).date()
            if not 0 <= (CalendarDate.fromisoformat(date) - today).days <= 15:
                return json.dumps(
                    {
                        **payload,
                        "error": "Ngày phải từ hôm nay đến 15 ngày tới tại địa điểm.",
                        "code": "forecast_date_out_of_range",
                    },
                    ensure_ascii=False,
                )

        params = {
            "latitude": place["latitude"],
            "longitude": place["longitude"],
            "timezone": "auto",
        }
        if date is not None and hour is not None:
            timestamp = f"{date}T{hour:02d}:00"
            params.update(
                hourly=",".join(HOURLY_FIELDS), start_hour=timestamp, end_hour=timestamp
            )
            data = _get_json(FORECAST_URL, params)
            payload["hourly"] = _forecast_rows(data["hourly"], HOURLY_FIELDS, "time")
        else:
            params["daily"] = ",".join(DAILY_FIELDS)
            if date is None:
                params.update(forecast_days=days, current=",".join(CURRENT_FIELDS))
            else:
                params.update(start_date=date, end_date=date)
            data = _get_json(FORECAST_URL, params)
            payload["daily"] = _forecast_rows(data["daily"], DAILY_FIELDS, "date")
            if date is None:
                current = data["current"]
                payload["current"] = {
                    "time": current["time"],
                    **{
                        label: current[field] for field, label in CURRENT_FIELDS.items()
                    },
                }
        payload["timezone"] = data["timezone"]
    except (httpx.HTTPError, ValueError, TypeError, KeyError, IndexError) as exc:
        logger.warning("open_meteo_forecast failed (%s)", type(exc).__name__)
        payload = {
            **SOURCE,
            "error": "Open-Meteo không thể hoàn thành yêu cầu dự báo.",
            "code": "tool_provider_error",
        }
    return json.dumps(payload, ensure_ascii=False)


def get_open_meteo_forecast_tool() -> StructuredTool:
    return StructuredTool.from_function(
        name="open_meteo_forecast",
        description=OPEN_METEO_FORECAST,
        func=open_meteo_forecast,
        args_schema=ForecastInput,
    )
