import json
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import Engine, text

from app.core.config import Settings
from app.main import create_app
from app.schemas.error import ErrorResponse
from app.schemas.sponsors import SponsorSearchResponse
from ingestion.update import Limits, update_register
from tests.fake_govuk import FakeGovUk, entries
from tests.helpers import UNREACHABLE_URL

ANYTHING_GOES = Limits(min_entries=0, max_removed=1)


def _search(client: TestClient, name: str, **params: Any) -> dict[str, Any]:
    response = client.get("/v1/sponsors", params={"name": name, **params})
    assert response.status_code == 200, response.text
    SponsorSearchResponse.model_validate_json(response.text, strict=True)
    body: dict[str, Any] = response.json()
    return body


def _names(body: dict[str, Any]) -> list[str]:
    return [result["name"] for result in body["results"]]


def _error(response: httpx2.Response) -> dict[str, Any]:
    ErrorResponse.model_validate_json(response.text, strict=True)
    error: dict[str, Any] = response.json()["error"]
    assert error["request_id"] == response.headers["X-Request-ID"]
    return error


@pytest.mark.usefixtures("loaded")
class TestSearch:
    def test_an_exact_name_with_its_source_and_licences(self, client: TestClient) -> None:
        body = _search(client, "ACME bakery limited")

        assert body["results"] == [
            {
                "name": "Acme Bakery Ltd",
                "town": "Leeds",
                "county": "West Yorkshire",
                "match": "exact",
                "licences": [{"type_rating": "Worker (A rating)", "route": "Skilled Worker"}],
            },
            {
                "name": "Acme Bakery Ltd",
                "town": "London",
                "county": None,
                "match": "exact",
                "licences": [
                    {"type_rating": "Temporary Worker (A rating)", "route": "Creative Worker"},
                    {"type_rating": "Worker (A rating)", "route": "Skilled Worker"},
                ],
            },
        ]
        assert body["message"] == (
            "“ACME bakery limited” is on the register as of 24 December 2026. "
            "Entries with the same name can be different companies, so check the town."
        )
        source = body["source"]
        assert (source["version"], source["published_on"], source["is_stale"]) == (
            1,
            "2026-12-24",
            False,
        )
        assert source["url"].startswith("https://www.gov.uk/government/publications/register-of")

    @pytest.mark.parametrize(
        ("name", "found", "match"),
        [
            ("acme", "Acme Bakery Ltd", "partial"),
            ("bob's", "BOBâ??S KITCHEN LIMITED T/A Bob's", "partial"),
            ("acme bakry", "Acme Bakery Ltd", "similar"),
            ("acmebakery", "Acme Bakery Ltd", "similar"),
            ("cafe zoe", "Café Zoë Limited", "exact"),
            ("the cafe zoe", "Café Zoë Limited", "exact"),
            ("K line", '"K" Line Example (UK) Limited', "partial"),
        ],
    )
    def test_parts_of_names_and_mistakes(
        self, client: TestClient, name: str, found: str, match: str
    ) -> None:
        best = _search(client, name)["results"][0]

        assert (best["name"], best["match"]) == (found, match)

    def test_a_similar_name_is_not_presented_as_a_match(self, client: TestClient) -> None:
        assert "“acme bakry” was not found" in _search(client, "acme bakry")["message"]

    def test_no_match_never_says_not_a_sponsor(self, client: TestClient) -> None:
        body = _search(client, "zzyzx llamas")

        assert (body["results"], body["total"]) == ([], 0)
        assert body["message"] == (
            "“zzyzx llamas” was not found on the register as of 24 December 2026. "
            "The employer may be listed under another name."
        )

    def test_filters(self, client: TestClient) -> None:
        assert len(_search(client, "acme", town="LEEDS")["results"]) == 1
        assert len(_search(client, "acme", town="west  yorkshire")["results"]) == 1
        in_london = _search(client, "acme", route="creative worker")["results"]
        assert [result["town"] for result in in_london] == ["London"]
        assert len(in_london[0]["licences"]) == 2  # the filter doesn't hide other licences
        assert "with these filters" in _search(client, "acme", town="Hull")["message"]

    def test_pages(self, client: TestClient, loaded: FakeGovUk, engine: Engine) -> None:
        loaded.publish(*entries(f"Example {letter}" for letter in "ABCDE"))
        update_register(engine, loaded.client(), limits=ANYTHING_GOES)

        pages = [_search(client, "example", limit=2, offset=offset) for offset in (0, 2, 4, 6)]

        assert [len(page["results"]) for page in pages] == [2, 2, 1, 0]
        assert {name for page in pages for name in _names(page)} == {
            f"Example {letter}" for letter in "ABCDE"
        }
        assert [page["total"] for page in pages] == [5, 5, 5, 5]
        assert "are on the register" in pages[3]["message"]

    def test_an_employer_that_left_is_not_found(
        self, client: TestClient, loaded: FakeGovUk, engine: Engine
    ) -> None:
        loaded.publish(*entries(["Somebody Else"]))
        update_register(engine, loaded.client(), limits=ANYTHING_GOES)

        assert _search(client, "acme bakery")["results"] == []

    @pytest.mark.parametrize(
        "name",
        [
            "'; DROP TABLE sponsors; --",
            "100% of_everything\\",
            "%%ab%%",
            "<script>alert(1)</script>",
            "北京 café ✨✨",
            "a" * 100,
            "((((aa",
        ],
    )
    def test_hostile_text_is_just_text(self, client: TestClient, name: str) -> None:
        _search(client, name)

        assert _search(client, "acme")["total"] == 2

    @pytest.mark.parametrize(
        "params",
        [
            {},
            {"name": "a"},
            {"name": "a" * 101},
            {"name": "ac\0me"},
            {"name": "ac\nme"},
            {"name": "acme", "town": "\0"},
            {"name": "acme", "limit": 0},
            {"name": "acme", "limit": 51},
            {"name": "acme", "offset": -1},
            {"name": "acme", "offset": 10**30},
            {"name": "acme", "limit": "many"},
        ],
    )
    def test_bad_parameters_are_refused(self, client: TestClient, params: dict[str, Any]) -> None:
        response = client.get("/v1/sponsors", params=params)

        assert response.status_code == 422
        assert _error(response)["code"] == "validation_error"

    @pytest.mark.parametrize("name", ["!!!", "  a  ", "%%%%"])
    def test_a_search_needs_two_letters_or_numbers(self, client: TestClient, name: str) -> None:
        response = client.get("/v1/sponsors", params={"name": name})

        assert response.status_code == 422
        assert _error(response)["code"] == "invalid_search"

    def test_the_search_text_is_not_logged(
        self, capsys: pytest.CaptureFixture[str], settings: Settings
    ) -> None:
        # Leaving the block waits for the log line, which is written after the response is sent.
        with TestClient(create_app(settings)) as client:
            client.get("/v1/sponsors", params={"name": "acme"}, headers={"X-Request-ID": "abc-1"})

        lines = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
        lines = [line for line in lines if line["logger"] != "httpx2"]  # the test client's own
        request = next(line for line in lines if line["event"] == "request")
        assert (request["path"], request["status_code"], request["request_id"]) == (
            "/v1/sponsors",
            200,
            "abc-1",
        )
        assert "acme" not in json.dumps(lines)


@pytest.mark.usefixtures("migrated")
def test_before_the_first_load(client: TestClient) -> None:
    response = client.get("/v1/sponsors", params={"name": "acme"})

    assert response.status_code == 503
    assert _error(response)["code"] == "data_not_loaded"


def test_when_the_database_is_down(capsys: pytest.CaptureFixture[str]) -> None:
    settings = Settings(environment="test", database_url=SecretStr(UNREACHABLE_URL))

    with TestClient(create_app(settings)) as client:
        response = client.get("/v1/sponsors", params={"name": "acme"})

    assert (response.status_code, response.headers["Retry-After"]) == (503, "10")
    assert _error(response)["code"] == "database_unavailable"
    assert "127.0.0.1" not in response.text
    logs = capsys.readouterr().out
    assert "database_unavailable" in logs
    assert "hunter2" not in logs


@pytest.mark.usefixtures("loaded")
def test_a_search_that_takes_too_long_is_stopped(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, migrated: Any
) -> None:
    monkeypatch.setattr("app.services.sponsors._TIMEOUT", "50ms")
    # Hold the table, so the search has to wait.
    migrated.execute(text("LOCK TABLE sponsors"))

    response = client.get("/v1/sponsors", params={"name": "acme"})

    migrated.rollback()
    assert response.status_code == 503
    assert _error(response)["code"] == "database_unavailable"
