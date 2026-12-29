"""An index that finds sponsors by similar spelling."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index(
        "ix_sponsors_search_name",
        "sponsors",
        ["search_name"],
        unique=False,
        postgresql_using="gin",
        postgresql_ops={"search_name": "gin_trgm_ops"},
        postgresql_where=sa.text("removed_version_id IS NULL"),
    )


def downgrade() -> None:
    op.drop_index("ix_sponsors_search_name", table_name="sponsors")
