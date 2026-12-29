"""Loads register entries into the sponsors table, changing only what is different."""

from collections.abc import Sequence
from dataclasses import dataclass

from psycopg import Connection as PsycopgConnection
from sqlalchemy import Connection, text

from app.services.names import search_name
from ingestion.register import Entry

_SAME_ENTRY = """
    s.name = n.name AND s.town = n.town AND s.county = n.county
    AND s.type_rating = n.type_rating AND s.route = n.route
"""


@dataclass(frozen=True)
class Changes:
    before: int
    added: int
    removed: int


def stage(connection: Connection, entries: Sequence[Entry]) -> Changes:
    """Copy the entries into a temporary table and count what would change."""
    connection.execute(
        text("""
            CREATE TEMPORARY TABLE new_sponsors (
                name text, search_name text, town text, county text, type_rating text, route text
            ) ON COMMIT DROP
        """)
    )
    driver = connection.connection.driver_connection
    assert isinstance(driver, PsycopgConnection)  # noqa: S101 - narrows type for mypy
    with driver.cursor() as cursor, cursor.copy("COPY new_sponsors FROM STDIN") as copy:
        for entry in entries:
            copy.write_row((entry.name, search_name(entry.name), *entry[1:]))
    # Without this, PostgreSQL guesses the size of the new table and compares slowly.
    connection.execute(text("ANALYZE new_sponsors"))

    row = connection.execute(
        text(f"""
            SELECT
                count(s.id) AS before,
                count(*) FILTER (WHERE s.id IS NULL) AS added,
                count(*) FILTER (WHERE n.name IS NULL) AS removed
            FROM (SELECT * FROM sponsors WHERE removed_version_id IS NULL) AS s
            FULL JOIN new_sponsors AS n ON {_SAME_ENTRY}
        """)  # noqa: S608 - no outside values
    ).one()
    return Changes(before=row.before, added=row.added, removed=row.removed)


def apply(connection: Connection, version_id: int) -> None:
    """Make the staged entries the live ones. Entries that left are marked, not deleted."""
    connection.execute(
        text(f"""
            UPDATE sponsors AS s SET removed_version_id = :version
            WHERE s.removed_version_id IS NULL
            AND NOT EXISTS (SELECT FROM new_sponsors AS n WHERE {_SAME_ENTRY})
        """),  # noqa: S608
        {"version": version_id},
    )
    connection.execute(
        text(f"""
            INSERT INTO sponsors
                (name, search_name, town, county, type_rating, route, added_version_id)
            SELECT n.name, n.search_name, n.town, n.county, n.type_rating, n.route, :version
            FROM new_sponsors AS n
            WHERE NOT EXISTS (
                SELECT FROM sponsors AS s WHERE s.removed_version_id IS NULL AND {_SAME_ENTRY}
            )
        """),  # noqa: S608
        {"version": version_id},
    )


def undo(connection: Connection, version_id: int) -> Changes:
    """Reverse what `apply` did for the live version."""
    before = connection.scalar(
        text("SELECT count(*) FROM sponsors WHERE removed_version_id IS NULL")
    )
    removed = connection.execute(
        text("DELETE FROM sponsors WHERE added_version_id = :version"), {"version": version_id}
    ).rowcount
    added = connection.execute(
        text("UPDATE sponsors SET removed_version_id = NULL WHERE removed_version_id = :version"),
        {"version": version_id},
    ).rowcount
    return Changes(before=before or 0, added=added, removed=removed)
