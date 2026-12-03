from types import SimpleNamespace

from starlette.requests import Request

from app.schemas.chat_context import BrowserLocation
from app.services import context_location


def test_geonames_city_and_unavailable_file(monkeypatch, tmp_path):
    geonames = tmp_path / "cities1000.txt"
    settings = SimpleNamespace(geonames_cities_path=str(geonames))
    monkeypatch.setattr(context_location, "get_settings", lambda: settings)
    location = BrowserLocation(
        source="browser", latitude=16.05, longitude=108.2, accuracy_m=20
    )
    assert context_location.browser_city(location) is None
    columns = ["1", "Đà Nẵng", "", "", "16.05", "108.2", "P", "PPLA", "VN"]
    geonames.write_text("\t".join([*columns, *([""] * 10)]) + "\n")
    assert context_location.browser_city(location).city == "Đà Nẵng"
    assert (
        context_location.browser_city(location.model_copy(update={"latitude": 16.4}))
        is None
    )
    assert (
        context_location.browser_city(
            location.model_copy(update={"accuracy_m": 50_000})
        )
        is None
    )
    assert (
        context_location.browser_city(location.model_copy(update={"longitude": 0}))
        is None
    )


def test_dbip_uses_public_ip_and_trusted_proxy_chain(monkeypatch, tmp_path):
    mmdb = tmp_path / "test.mmdb"
    mmdb.touch()
    settings = SimpleNamespace(
        chat_context_trusted_proxies="172.19.0.0/24", dbip_city_path=str(mmdb)
    )
    monkeypatch.setattr(context_location, "get_settings", lambda: settings)
    looked_up = []

    class FakeDB:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def get(self, ip):
            looked_up.append(ip)
            return {"subdivisions": [{"names": {"en": "Test region"}}]}

    monkeypatch.setattr(context_location.maxminddb, "open_database", lambda _: FakeDB())

    def request(peer, forwarded):
        return Request(
            {
                "type": "http",
                "client": (peer, 1200),
                "headers": [(b"x-forwarded-for", forwarded.encode())],
            }
        )

    assert context_location.ip_city(request("127.0.0.1", "8.8.8.8")) is None
    region = context_location.ip_city(
        request("172.19.0.2", "1.1.1.1, 8.8.8.8, 172.19.0.3")
    )
    assert region.region == "Test region"
    assert context_location.ip_city(request("172.19.0.2", "8.8.8.8")) == region
    assert looked_up == ["8.8.8.8"]
