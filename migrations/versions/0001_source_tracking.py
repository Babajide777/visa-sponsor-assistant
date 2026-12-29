"""Extensions, and the tables that track GOV.UK sources, their versions and update runs."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")  # compares embeddings
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")  # finds similar spellings
    op.create_table(
        "sources",
        sa.Column("id", sa.Integer(), sa.Identity(always=True), nullable=False),
        sa.Column("key", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("page_url", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("max_age_hours", sa.Integer(), server_default=sa.text("24"), nullable=False),
        sa.Column("enabled", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.CheckConstraint(
            "kind IN ('register', 'occupations', 'shortage_list', 'rules', 'guidance')",
            name=op.f("ck_sources_kind"),
        ),
        sa.CheckConstraint("max_age_hours > 0", name=op.f("ck_sources_max_age_hours")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sources")),
        sa.UniqueConstraint("key", name=op.f("uq_sources_key")),
    )
    op.create_table(
        "source_versions",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("source_id", sa.Integer(), nullable=False),
        sa.Column("content_hash", sa.Text(), nullable=False),
        sa.Column("file_url", sa.Text(), nullable=False),
        sa.Column("published_on", sa.Date(), nullable=True),
        sa.Column("effective_from", sa.Date(), nullable=True),
        sa.Column(
            "fetched_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("status", sa.Text(), server_default=sa.text("'staged'"), nullable=False),
        sa.CheckConstraint(
            "status IN ('staged', 'live', 'retired', 'rejected')",
            name=op.f("ck_source_versions_status"),
        ),
        sa.ForeignKeyConstraint(
            ["source_id"], ["sources.id"], name=op.f("fk_source_versions_source_id")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_source_versions")),
    )
    op.create_index(
        "ix_source_versions_source_id_fetched_at",
        "source_versions",
        ["source_id", "fetched_at"],
        unique=False,
    )
    op.create_index(
        "uq_source_versions_one_live",
        "source_versions",
        ["source_id"],
        unique=True,
        postgresql_where=sa.text("status = 'live'"),
    )
    op.create_table(
        "ingestion_runs",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("source_id", sa.Integer(), nullable=False),
        sa.Column("source_version_id", sa.BigInteger(), nullable=True),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("result", sa.Text(), nullable=True),
        sa.Column("rows_added", sa.Integer(), nullable=True),
        sa.Column("rows_removed", sa.Integer(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "result IN ('unchanged', 'updated', 'rejected', 'failed')",
            name=op.f("ck_ingestion_runs_result"),
        ),
        sa.CheckConstraint(
            "(finished_at IS NULL) = (result IS NULL)",
            name=op.f("ck_ingestion_runs_finished_has_result"),
        ),
        sa.CheckConstraint(
            "rows_added >= 0 AND rows_removed >= 0", name=op.f("ck_ingestion_runs_row_counts")
        ),
        sa.ForeignKeyConstraint(
            ["source_id"], ["sources.id"], name=op.f("fk_ingestion_runs_source_id")
        ),
        sa.ForeignKeyConstraint(
            ["source_version_id"],
            ["source_versions.id"],
            name=op.f("fk_ingestion_runs_source_version_id"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ingestion_runs")),
    )
    op.create_index(
        "ix_ingestion_runs_source_id_started_at",
        "ingestion_runs",
        ["source_id", "started_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_ingestion_runs_source_id_started_at", table_name="ingestion_runs")
    op.drop_table("ingestion_runs")
    op.drop_index(
        "uq_source_versions_one_live",
        table_name="source_versions",
        postgresql_where=sa.text("status = 'live'"),
    )
    op.drop_index("ix_source_versions_source_id_fetched_at", table_name="source_versions")
    op.drop_table("source_versions")
    op.drop_table("sources")
    op.execute("DROP EXTENSION pg_trgm")
    op.execute("DROP EXTENSION vector")
