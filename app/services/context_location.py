"""Tra cứu vị trí thô từ bộ dữ liệu địa phương."""

from functools import lru_cache
from ipaddress import ip_address, ip_network
from math import cos, radians, sin
from pathlib import Path
from time import monotonic

import maxminddb
from fastapi import Request

from app.core.config import get_settings
from app.schemas.chat_context import BrowserLocation, NormalizedLocation

_MAX_ACCURACY_M = 10_000
_IP_LOOKUP_TTL_SECONDS = 900
_MAX_CITY_DISTANCE_KM = 30
_MIN_CITY_SIMILARITY = cos(_MAX_CITY_DISTANCE_KM / 6371)


def _unit_vector(latitude: float, longitude: float) -> tuple[float, float, float]:
    lat, lon = radians(latitude), radians(longitude)
    return cos(lat) * cos(lon), cos(lat) * sin(lon), sin(lat)


@lru_cache(maxsize=2)
def _cities(path: Path, modified_at: int) -> list[tuple[float, float, float, str, str]]:
    cities = []
    with path.open(encoding="utf-8") as source:
        for line in source:
            fields = line.rstrip("\n").split("\t")
            if len(fields) >= 19 and fields[1] and fields[8]:
                cities.append(
                    (
                        *_unit_vector(float(fields[4]), float(fields[5])),
                        fields[1],
                        fields[8],
                    )
                )
    return cities


def browser_city(location: BrowserLocation) -> NormalizedLocation | None:
    if location.accuracy_m > _MAX_ACCURACY_M:
        return None
    path = Path(get_settings().geonames_cities_path)
    try:
        cities = _cities(path, path.stat().st_mtime_ns)
    except (OSError, ValueError):
        return None
    x, y, z = _unit_vector(location.latitude, location.longitude)
    closest = None
    similarity = _MIN_CITY_SIMILARITY
    for city_x, city_y, city_z, name, country in cities:
        candidate = x * city_x + y * city_y + z * city_z
        if candidate > similarity:
            closest = (name, country)
            similarity = candidate
    if closest is None:
        return None
    return NormalizedLocation(
        source="browser", city=closest[0], country_code=closest[1]
    )


@lru_cache(maxsize=8)
def _trusted_proxy_networks(configured: str):
    return tuple(
        ip_network(item.strip()) for item in configured.split(",") if item.strip()
    )


def ip_city(request: Request) -> NormalizedLocation | None:
    if not request.client:
        return None
    try:
        address = ip_address(request.client.host)
        proxies = _trusted_proxy_networks(get_settings().chat_context_trusted_proxies)
        for forwarded in reversed(
            request.headers.get("x-forwarded-for", "").split(",")
        ):
            if not forwarded.strip() or not any(address in proxy for proxy in proxies):
                break
            address = ip_address(forwarded.strip())
        if not address.is_global or address.is_multicast:
            return None
        path = Path(get_settings().dbip_city_path)
        return _lookup_ip(
            path,
            str(address),
            path.stat().st_mtime_ns,
            int(monotonic()) // _IP_LOOKUP_TTL_SECONDS,
        )
    except (OSError, ValueError, maxminddb.InvalidDatabaseError):
        return None


@lru_cache(maxsize=256)
def _lookup_ip(
    path: Path, address: str, file_version: int, ttl_period: int
) -> NormalizedLocation | None:
    """Cache thay đổi khi IP, phiên bản tệp hoặc chu kỳ làm mới thay đổi."""
    with maxminddb.open_database(str(path)) as database:
        entry = database.get(address) or {}
    city = entry.get("city", {}).get("names", {}).get("en")
    regions = entry.get("subdivisions", [])
    region = regions[0].get("names", {}).get("en") if regions else None
    if not city and not region:
        return None
    return NormalizedLocation(
        source="ip",
        city=city,
        region=region,
        country_code=entry.get("country", {}).get("iso_code"),
    )
