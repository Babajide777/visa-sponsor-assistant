from collections.abc import Callable

import httpx2
import pytest
from fastapi.testclient import TestClient

from ops import smoke_test

URL = "http://app.test"
READY = {"/health/ready": httpx2.Response(200, json={"version": "abc1234"})}
SEARCH = {
    "/v1/sponsors": httpx2.Response(200, json={"results": [{"name": "Tesco Stores Limited"}]})
}
FRESH = {"key": "register", "is_stale": False, "published_on": "2026-12-24", "checked_at": "now"}
DATA = {"/v1/data-status": httpx2.Response(200, json={"sources": [FRESH]})}


def _app(answers: dict[str, httpx2.Response]) -> httpx2.Client:
    def answer(request: httpx2.Request) -> httpx2.Response:
        if request.url.path not in answers:
            raise httpx2.ConnectError("refused")
        return answers[request.url.path]

    return httpx2.Client(base_url=URL, transport=httpx2.MockTransport(answer))


def _run(answers: dict[str, httpx2.Response], *options: str) -> int:
    return smoke_test.main([URL, "--wait", "0", *options], _app(answers))


def test_a_healthy_app_passes(capsys: pytest.CaptureFixture[str]) -> None:
    assert _run(READY | SEARCH | DATA, "--version", "abc1234") == 0
    assert "Tesco Stores Limited" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("answers", "options", "message"),
    [
        ({}, [], "no answer"),
        ({"/health/ready": httpx2.Response(503)}, [], "answered 503"),
        ({"/health/ready": httpx2.Response(200, text="<html>")}, [], "didn't answer as expected"),
        (READY, ["--version", "def5678"], "abc1234 is still running, not def5678"),
        (READY, [], "gave no answer"),
        (READY | {"/v1/sponsors": httpx2.Response(503, text="empty")}, [], "answered 503: empty"),
        (READY | {"/v1/sponsors": httpx2.Response(200, json={"results": []})}, [], "find it first"),
        (
            READY
            | SEARCH
            | {
                "/v1/data-status": httpx2.Response(
                    200, json={"sources": [FRESH | {"is_stale": True}]}
                )
            },
            [],
            "Out of date, or never loaded: register",
        ),
    ],
)
def test_problems_are_reported(
    answers: dict[str, httpx2.Response],
    options: list[str],
    message: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert _run(answers, *options) == 1
    assert message in capsys.readouterr().err


def test_waits_for_the_new_version() -> None:
    versions = iter(["old", "old", "new"])
    client = httpx2.Client(
        base_url=URL,
        transport=httpx2.MockTransport(
            lambda _: httpx2.Response(200, json={"version": next(versions)})
        ),
    )
    waits: list[float] = []
    sleep: Callable[[float], None] = waits.append

    assert smoke_test.wait_until_ready(client, "new", 60, sleep, lambda: 0) == "new"
    assert waits == [5, 5]


@pytest.mark.usefixtures("loaded")
def test_understands_what_the_real_app_answers(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(smoke_test, "KNOWN_EMPLOYER", "acme")

    assert smoke_test.main([URL], client) == 0
