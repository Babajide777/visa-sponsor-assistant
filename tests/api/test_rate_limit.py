from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app

SEARCH = "/v1/sponsors?name=acme"


def _client(settings: Settings, header: str | None = None) -> TestClient:
    limited = settings.model_copy(update={"rate_limit_per_visitor": 2, "client_ip_header": header})
    return TestClient(create_app(limited))


def test_too_many_requests(settings: Settings) -> None:
    client = _client(settings)
    allowed = [client.get("/v1/data-status"), client.get("/health/ready")]

    refused = client.get(SEARCH)

    assert [response.status_code for response in allowed] == [200, 200]
    assert refused.status_code == 429
    assert refused.json()["error"]["code"] == "rate_limited"
    assert 1 <= int(refused.headers["Retry-After"]) <= 60
    assert client.get("/health/live").status_code == 200  # the host must always get an answer


def test_requests_that_fail_validation_count_too(settings: Settings) -> None:
    client = _client(settings)

    codes = [client.get("/v1/sponsors").status_code for _ in range(3)]

    assert codes == [422, 422, 429]


def test_visitors_behind_a_proxy_are_counted_separately(settings: Settings) -> None:
    client = _client(settings, header="CF-Connecting-IP")
    one, two = {"CF-Connecting-IP": "203.0.113.1"}, {"CF-Connecting-IP": "203.0.113.2"}

    first = [client.get("/v1/data-status", headers=one).status_code for _ in range(3)]

    assert first == [200, 200, 429]
    assert client.get("/v1/data-status", headers=two).status_code == 200


def test_other_address_headers_are_ignored(settings: Settings) -> None:
    client = _client(settings)

    codes = [
        client.get("/v1/data-status", headers={"X-Forwarded-For": f"203.0.113.{n}"}).status_code
        for n in range(3)
    ]

    assert codes == [200, 200, 429]
