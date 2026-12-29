import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.core.config import Settings
from app.main import create_app
from tests.helpers import UNREACHABLE_URL


def test_live(client: TestClient) -> None:
    response = client.get("/health/live")

    assert (response.status_code, response.json()) == (200, {"status": "ok"})


def test_ready_when_the_database_answers(client: TestClient) -> None:
    response = client.get("/health/ready")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "version": "0.1.0",
        "environment": "test",
        "checks": {"database": "ok"},
    }


def test_alive_but_not_ready_when_the_database_is_down(capsys: pytest.CaptureFixture[str]) -> None:
    settings = Settings(environment="test", database_url=SecretStr(UNREACHABLE_URL))

    with TestClient(create_app(settings)) as client:
        live, ready = client.get("/health/live"), client.get("/health/ready")

    assert live.status_code == 200
    assert ready.status_code == 503
    assert ready.json()["checks"] == {"database": "fail"}
    assert "127.0.0.1" not in ready.text  # the reason is for the logs, not the public
    logs = capsys.readouterr().out
    assert "database_check_failed" in logs
    assert "hunter2" not in logs


@pytest.mark.parametrize(("environment", "expected"), [("local", 200), ("production", 404)])
def test_docs_are_off_in_production(environment: str, expected: int) -> None:
    settings = Settings.model_validate(
        {"environment": environment, "database_url": UNREACHABLE_URL, "enable_docs": None}
    )

    client = TestClient(create_app(settings))

    assert client.get("/docs").status_code == expected
    assert client.get("/openapi.json").status_code == expected
