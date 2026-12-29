"""Checks a running app from the outside: `python -m ops.smoke_test https://example.com`.

Runs after every deployment and every scheduled update. Exits with 1 if anything is wrong.
"""

import argparse
import sys
import time
from collections.abc import Callable, Sequence
from typing import Any, Final

import httpx2

RETRY_SECONDS: Final = 5
# A large employer that has been on the register for years.
KNOWN_EMPLOYER: Final = "tesco stores"


class SmokeTestError(Exception):
    """The app isn't doing its job."""


def wait_until_ready(
    client: httpx2.Client,
    version: str | None,
    wait_seconds: float,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> str:
    """Wait for the app to wake up, and for `version` to replace the one before."""
    deadline = clock() + wait_seconds
    while True:
        running, problem = _running_version(client)
        if running is not None and version in {None, running}:
            return running
        if running is not None:
            problem = f"version {running} is still running, not {version}"
        if clock() >= deadline:
            raise SmokeTestError(f"Not ready after {wait_seconds:.0f} seconds: {problem}.")
        sleep(RETRY_SECONDS)


def _running_version(client: httpx2.Client) -> tuple[str | None, str]:
    try:
        response = client.get("/health/ready")
    except httpx2.TransportError as error:
        return None, f"no answer ({type(error).__name__})"
    if not response.is_success:
        return None, f"/health/ready answered {response.status_code}"
    try:
        return str(response.json()["version"]), ""
    except (ValueError, KeyError, TypeError):
        return None, "/health/ready didn't answer as expected"


def check_search(client: httpx2.Client) -> str:
    results = _get(client, "/v1/sponsors", {"name": KNOWN_EMPLOYER})["results"]
    if not results or KNOWN_EMPLOYER not in results[0]["name"].lower():
        raise SmokeTestError(f"Searching for {KNOWN_EMPLOYER!r} didn't find it first.")
    return str(results[0]["name"])


def check_data(client: httpx2.Client) -> str:
    body = _get(client, "/v1/data-status")
    stale = [source["key"] for source in body["sources"] if source["is_stale"]]
    if stale or not body["sources"]:
        raise SmokeTestError(f"Out of date, or never loaded: {', '.join(stale) or 'everything'}.")
    return ", ".join(
        f"{source['key']} published {source['published_on']}, checked {source['checked_at']}"
        for source in body["sources"]
    )


def _get(client: httpx2.Client, path: str, params: dict[str, str] | None = None) -> Any:
    try:
        response = client.get(path, params=params)
    except httpx2.TransportError as error:
        raise SmokeTestError(f"{path} gave no answer ({type(error).__name__}).") from error
    if not response.is_success:
        raise SmokeTestError(f"{path} answered {response.status_code}: {response.text[:300]}")
    return response.json()


def main(argv: Sequence[str] | None = None, client: httpx2.Client | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ops.smoke_test", description="Check a running app.")
    parser.add_argument("url", help="where the app is, such as https://example.com")
    parser.add_argument("--version", help="the version that should be running")
    parser.add_argument(
        "--wait", type=float, default=180, metavar="SECONDS", help="how long to wait for the app"
    )
    arguments = parser.parse_args(argv)

    with client or httpx2.Client(base_url=arguments.url, timeout=30) as app:
        try:
            print("Running version:", wait_until_ready(app, arguments.version, arguments.wait))
            print("Search works:", check_search(app))
            print("Data is fresh:", check_data(app))
        except SmokeTestError as error:
            print(f"Failed: {error}", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
