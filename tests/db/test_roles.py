"""The access each database role has. The API and update tests also run with these roles."""

import pytest
from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import ProgrammingError

from app.core.config import Settings
from app.db.engine import make_engine
from app.db.models import Base

ACTIONS = ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE")
TABLES = sorted(Base.metadata.tables)

READ = {"SELECT"}
INGEST_ACCESS = {
    "sources": {"SELECT", "UPDATE"},
    "source_versions": {"SELECT", "INSERT", "UPDATE"},
    "ingestion_runs": {"SELECT", "INSERT", "UPDATE"},
    "sponsors": {"SELECT", "INSERT", "UPDATE", "DELETE"},
}


def _access(connection: Connection, role: str, table: str) -> set[str]:
    return {
        action
        for action in ACTIONS
        if connection.scalar(
            text("SELECT has_table_privilege(:role, :table, :action)"),
            {"role": role, "table": table, "action": action},
        )
    }


# A new table fails here until its migration decides who can use it.
@pytest.mark.parametrize("table", TABLES)
def test_access_to_each_table(migrated: Connection, table: str) -> None:
    assert _access(migrated, "visa_api", table) == READ
    assert _access(migrated, "visa_ingest", table) == INGEST_ACCESS[table]


@pytest.mark.parametrize(
    "statement",
    [
        "DELETE FROM sponsors",
        "UPDATE sponsors SET name = 'x'",
        "TRUNCATE sponsors",
        "DROP TABLE sponsors",
        "CREATE TABLE mine (id int)",
    ],
)
def test_the_api_is_refused_when_it_tries_to_change_data(
    settings: Settings, statement: str
) -> None:
    engine = make_engine(settings)
    with engine.connect() as connection, pytest.raises(ProgrammingError, match=r"denied|owner"):
        connection.execute(text(statement))
    engine.dispose()


def test_the_update_job_cannot_change_tables(engine: Engine) -> None:
    with engine.connect() as connection, pytest.raises(ProgrammingError, match="owner"):
        connection.execute(text("DROP TABLE sponsors"))
