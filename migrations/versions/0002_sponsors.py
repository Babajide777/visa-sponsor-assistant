"""The sponsors table, and the register as the first source."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "sponsors",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("search_name", sa.Text(), nullable=False),
        sa.Column("town", sa.Text(), nullable=False),
        sa.Column("county", sa.Text(), nullable=False),
        sa.Column("type_rating", sa.Text(), nullable=False),
        sa.Column("route", sa.Text(), nullable=False),
        sa.Column("added_version_id", sa.BigInteger(), nullable=False),
        sa.Column("removed_version_id", sa.BigInteger(), nullable=True),
        sa.ForeignKeyConstraint(
            ["added_version_id"], ["source_versions.id"], name=op.f("fk_sponsors_added_version_id")
        ),
        sa.ForeignKeyConstraint(
            ["removed_version_id"],
            ["source_versions.id"],
            name=op.f("fk_sponsors_removed_version_id"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sponsors")),
    )
    op.create_index(
        "uq_sponsors_listed_entry",
        "sponsors",
        ["name", "town", "county", "type_rating", "route"],
        unique=True,
        postgresql_where=sa.text("removed_version_id IS NULL"),
    )
    op.execute(
        """
        INSERT INTO sources (key, name, page_url, kind) VALUES (
            'sponsor_register',
            'Register of licensed sponsors: workers',
            'https://www.gov.uk/government/publications/register-of-licensed-sponsors-workers',
            'register'
        )
        """
    )


def downgrade() -> None:
    op.drop_index(
        "uq_sponsors_listed_entry",
        table_name="sponsors",
        postgresql_where=sa.text("removed_version_id IS NULL"),
    )
    op.drop_table("sponsors")
    # Its versions and runs describe data that no longer exists.
    op.execute("DELETE FROM ingestion_runs")
    op.execute("DELETE FROM source_versions")
    op.execute("DELETE FROM sources WHERE key = 'sponsor_register'")
