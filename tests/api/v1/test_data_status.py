import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, text


@pytest.mark.usefixtures("migrated")
def test_never_loaded_is_stale(client: TestClient) -> None:
    body = client.get("/v1/data-status").json()

    source = body["sources"][0]
    assert body["is_stale"] is True
    assert (source["key"], source["version"], source["checked_at"], source["is_stale"]) == (
        "sponsor_register",
        None,
        None,
        True,
    )


@pytest.mark.usefixtures("loaded")
def test_fresh_after_an_update(client: TestClient) -> None:
    body = client.get("/v1/data-status").json()

    assert body["is_stale"] is False
    assert body["sources"][0]["published_on"] == "2026-12-24"


@pytest.mark.usefixtures("loaded")
def test_stale_when_only_failed_checks_are_recent(client: TestClient, migrated: Connection) -> None:
    migrated.execute(
        text("""
            UPDATE ingestion_runs
            SET started_at = now() - interval '26 hours', finished_at = now() - interval '25 hours'
        """)
    )
    migrated.execute(
        text("""
            INSERT INTO ingestion_runs (source_id, finished_at, result)
            SELECT id, now(), 'failed' FROM sources
        """)
    )
    migrated.commit()

    assert client.get("/v1/data-status").json()["is_stale"] is True
    assert client.get("/v1/sponsors?name=acme").json()["source"]["is_stale"] is True
