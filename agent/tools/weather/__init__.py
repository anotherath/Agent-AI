"""Nhóm tool dự báo thời tiết."""

from langchain_core.tools import BaseTool

from agent.tools.weather.open_meteo_forecast import get_open_meteo_forecast_tool


def get_weather_tools() -> list[BaseTool]:
    return [get_open_meteo_forecast_tool()]
