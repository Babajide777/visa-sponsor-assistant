import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, inspect, text

from app.core.config import get_settings

TABLES = {"sources", "source_versions", "ingestion_runs", "sponsors"}


def _extensions(connection: Connection) -> set[str]:
    return set(connection.scalars(text("SELECT extname FROM pg_extension")))


def test_migrations_run_up_and_down(migrated: Connection, alembic_config: Config) -> None:
    assert set(inspect(migrated).get_table_names()) >= TABLES
    assert _extensions(migrated) >= {"vector", "pg_trgm"}

    command.downgrade(alembic_config, "base")
    assert set(inspect(migrated).get_table_names()) == {"alembic_version"}
    assert not _extensions(migrated) & {"vector", "pg_trgm"}

    command.upgrade(alembic_config, "head")
    assert set(inspect(migrated).get_table_names()) >= TABLES


@pytest.mark.usefixtures("migrated")
def test_models_and_migrations_match(alembic_config: Config) -> None:
    # Raises if someone changes a model and forgets the migration.
    command.check(alembic_config)


def test_migrations_use_database_url(
    empty_database_url: str, alembic_config: Config, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATABASE_URL", empty_database_url)
    get_settings.cache_clear()
    try:
        command.upgrade(alembic_config, "head")
        command.check(alembic_config)
    finally:
        get_settings.cache_clear()
