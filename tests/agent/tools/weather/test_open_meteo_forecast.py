from __future__ import annotations

import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import httpx
import pytest
from pydantic import ValidationError

from agent.tools.registry import get_tool

CITY = {
    "name": "Đà Nẵng",
    "country_code": "VN",
    "latitude": 16.07,
    "longitude": 108.22,
    "timezone": "Asia/Ho_Chi_Minh",
}
TOOL_MODULE = "agent.tools.weather.open_meteo_forecast.httpx.get"


@pytest.fixture
def open_meteo(monkeypatch):
    requests = []
    responses = iter(())

    def get(url, *, params, timeout):
        requests.append((url, params, timeout))
        status, data = next(responses)
        return httpx.Response(status, json=data, request=httpx.Request("GET", url))

    def setup(*data, status=200):
        nonlocal responses
        responses = iter((status, item) for item in data)
        requests.clear()
        return requests

    monkeypatch.setattr(TOOL_MODULE, get)
    return setup


def test_forecast_resolves_city_and_returns_daily_forecast(open_meteo):
    calls = open_meteo(
        {"results": [CITY]},
        {
            "timezone": CITY["timezone"],
            "current": {
                "time": "2026-12-04T12:00",
                "temperature_2m": 28.3,
                "weather_code": 1,
                "wind_speed_10m": 10.2,
            },
            "daily": {
                "time": ["2026-12-04"],
                "temperature_2m_min": [24.2],
                "temperature_2m_max": [30.5],
                "precipitation_probability_max": [40],
                "precipitation_sum": [None],
                "wind_speed_10m_max": [18],
                "weather_code": [3],
            },
        },
    )
    out = json.loads(
        get_tool("open_meteo_forecast").invoke(
            {"location": " Đà Nẵng ", "country_code": "vn", "days": 1}
        )
    )
    assert calls[0][1]["name"] == "Đà Nẵng"
    assert calls[0][1]["countryCode"] == "VN"
    assert calls[1][1]["forecast_days"] == 1
    assert calls[1][1]["timezone"] == "auto"
    assert out["location"]["name"] == "Đà Nẵng"
    assert out["timezone"] == CITY["timezone"]
    assert out["current"]["temp_c"] == 28.3
    assert out["daily"][0]["max_precip_pct"] == 40
    assert out["daily"][0]["precip_mm"] is None
    assert out["url"] == "https://open-meteo.com/"


def test_forecast_requests_exact_local_hour(open_meteo):
    date = (
        datetime.now(ZoneInfo(CITY["timezone"])).date() + timedelta(days=1)
    ).isoformat()
    time = f"{date}T18:00"
    calls = open_meteo(
        {"results": [CITY]},
        {
            "timezone": CITY["timezone"],
            "hourly": {
                "time": [time],
                "temperature_2m": [26],
                "precipitation_probability": [15],
                "precipitation": [0],
                "wind_speed_10m": [12],
                "weather_code": [1],
            },
        },
    )
    out = json.loads(
        get_tool("open_meteo_forecast").invoke(
            {"location": "Đà Nẵng", "date": date, "hour": 18}
        )
    )
    assert calls[1][1]["start_hour"] == calls[1][1]["end_hour"] == time
    assert out["hourly"][0]["time"] == time
    assert out["hourly"][0]["precip_pct"] == 15


def test_forecast_handles_bad_arguments_and_provider_errors(open_meteo):
    tool = get_tool("open_meteo_forecast")
    with pytest.raises(ValidationError):
        tool.invoke({"location": "Đà Nẵng", "hour": 19})
    with pytest.raises(ValidationError):
        tool.invoke({"location": "Đà Nẵng", "date": "2026-02-30"})

    calls = open_meteo({})
    out = json.loads(tool.invoke({"location": "Unknown"}))
    assert out["code"] == "location_not_found"
    assert len(calls) == 1

    calls = open_meteo({"results": [CITY]})
    out = json.loads(tool.invoke({"location": "Đà Nẵng", "date": "2000-01-01"}))
    assert out["code"] == "forecast_date_out_of_range"
    assert len(calls) == 1

    open_meteo({"reason": "private diagnostic"}, status=503)
    out = json.loads(tool.invoke({"location": "Đà Nẵng"}))
    assert out["code"] == "tool_provider_error"
    assert "private diagnostic" not in out["error"]
