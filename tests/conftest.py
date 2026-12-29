"""Shared fixtures. Tests use the server in DATABASE_URL, but never the database it names."""

import uuid
from collections.abc import Iterator

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import Connection, Engine, create_engine, make_url, text

from app.core.config import Settings
from app.db.engine import make_engine
from app.main import create_app
from ingestion.update import Limits, update_register
from tests.fake_govuk import FakeGovUk
from tests.helpers import ALEMBIC_INI


@pytest.fixture
def empty_database_url() -> Iterator[str]:
    """A new, empty database, deleted afterwards. Your development data is never touched."""
    server = make_url(Settings().database_url.get_secret_value())
    name = f"test_{uuid.uuid4().hex}"
    admin = create_engine(server, isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(text(f'CREATE DATABASE "{name}"'))
    try:
        yield server.set(database=name).render_as_string(hide_password=False)
    finally:
        with admin.connect() as connection:
            connection.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
        admin.dispose()


def _settings(url: str, role: str | None = None) -> Settings:
    if role:
        url = (
            make_url(url)
            .update_query_dict({"options": f"-c role={role}"})
            .render_as_string(hide_password=False)
        )
    return Settings(environment="test", database_url=SecretStr(url))


@pytest.fixture
def settings(empty_database_url: str, migrated: Connection) -> Settings:
    """The app's settings. As in production, it can only read."""
    return _settings(empty_database_url, "visa_api")


@pytest.fixture
def owner_engine(empty_database_url: str) -> Iterator[Engine]:
    """Can do anything. For migrations, and for tests that arrange data by hand."""
    engine = make_engine(_settings(empty_database_url))
    yield engine
    engine.dispose()


@pytest.fixture
def engine(empty_database_url: str, migrated: Connection) -> Iterator[Engine]:
    """Has the update job's access, as in production."""
    engine = make_engine(_settings(empty_database_url, "visa_ingest"))
    yield engine
    engine.dispose()


@pytest.fixture
def alembic_config() -> Config:
    return Config(ALEMBIC_INI)


@pytest.fixture
def migrated(owner_engine: Engine, alembic_config: Config) -> Iterator[Connection]:
    """A connection to a database with every migration applied."""
    with owner_engine.connect() as connection:
        alembic_config.attributes["connection"] = connection
        command.upgrade(alembic_config, "head")
        connection.commit()
        yield connection


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings)) as client:
        yield client


@pytest.fixture
def loaded(engine: Engine) -> FakeGovUk:
    """The sample register is loaded. Returns the stand-in for GOV.UK, to publish changes."""
    govuk = FakeGovUk()
    update_register(engine, govuk.client(), limits=Limits(min_entries=1, max_removed=1))
    return govuk
