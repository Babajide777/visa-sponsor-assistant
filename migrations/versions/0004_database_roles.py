"""Separate database roles for the API and the update job, each with only the access it needs.

Migrations run as the owner. The roles can't log in until someone gives them a password, which
never goes in this repository: see docs/runbook.md. A later migration that adds a table must
also grant access to it.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ROLES = ("visa_api", "visa_ingest")


def upgrade() -> None:
    for role in ROLES:
        # Roles belong to the server, not to one database, so this one may exist already.
        op.execute(
            f"""
            DO $$ BEGIN
                CREATE ROLE {role} NOLOGIN;
            EXCEPTION WHEN duplicate_object OR unique_violation THEN NULL;
            END $$
            """
        )
        op.execute(f"GRANT USAGE ON SCHEMA public TO {role}")
        op.execute(f"GRANT SELECT ON sources, source_versions, ingestion_runs, sponsors TO {role}")
    # Locking a row needs UPDATE, and the job locks its source so that only one runs at a time.
    op.execute("GRANT UPDATE ON sources TO visa_ingest")
    op.execute("GRANT INSERT, UPDATE ON source_versions, ingestion_runs TO visa_ingest")
    # Rolling back deletes the entries that the bad version added.
    op.execute("GRANT INSERT, UPDATE, DELETE ON sponsors TO visa_ingest")


def downgrade() -> None:
    # The roles stay, because another database on the server may use them.
    for role in ROLES:
        op.execute(f"REVOKE ALL ON sources, source_versions, ingestion_runs, sponsors FROM {role}")
        op.execute(f"REVOKE USAGE ON SCHEMA public FROM {role}")
