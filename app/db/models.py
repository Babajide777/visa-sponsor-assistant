"""Database tables. After a change here, add a migration (see the README)."""

from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    MetaData,
    Text,
    func,
    text,
    true,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# Predictable constraint names, so a migration can refer to them later.
_NAMES = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=_NAMES)
    type_annotation_map = {str: Text, datetime: DateTime(timezone=True)}  # noqa: RUF012


class Source(Base):
    """A GOV.UK page or file we follow."""

    __tablename__ = "sources"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('register', 'occupations', 'shortage_list', 'rules', 'guidance')",
            name="kind",
        ),
        CheckConstraint("max_age_hours > 0", name="max_age_hours"),
    )

    id: Mapped[int] = mapped_column(Identity(always=True), primary_key=True)
    key: Mapped[str] = mapped_column(unique=True)
    name: Mapped[str]
    page_url: Mapped[str]
    kind: Mapped[str]
    max_age_hours: Mapped[int] = mapped_column(server_default=text("24"))
    enabled: Mapped[bool] = mapped_column(server_default=true())


class SourceVersion(Base):
    """One version of a source's content. Every fact and passage points to one of these."""

    __tablename__ = "source_versions"
    __table_args__ = (
        CheckConstraint("status IN ('staged', 'live', 'retired', 'rejected')", name="status"),
        Index("ix_source_versions_source_id_fetched_at", "source_id", "fetched_at"),
        # The database itself refuses a second live version of the same source.
        Index(
            "uq_source_versions_one_live",
            "source_id",
            unique=True,
            postgresql_where=text("status = 'live'"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("sources.id"))
    # Not unique: GOV.UK can publish a change and then go back to the earlier content.
    content_hash: Mapped[str]
    file_url: Mapped[str]
    published_on: Mapped[date | None]
    effective_from: Mapped[date | None]
    fetched_at: Mapped[datetime] = mapped_column(server_default=func.now())
    status: Mapped[str] = mapped_column(server_default=text("'staged'"))


class IngestionRun(Base):
    """One update attempt for one source, recorded even when nothing changed."""

    __tablename__ = "ingestion_runs"
    __table_args__ = (
        CheckConstraint("result IN ('unchanged', 'updated', 'rejected', 'failed')", name="result"),
        # A run without a result is still going, or it crashed.
        CheckConstraint("(finished_at IS NULL) = (result IS NULL)", name="finished_has_result"),
        CheckConstraint("rows_added >= 0 AND rows_removed >= 0", name="row_counts"),
        Index("ix_ingestion_runs_source_id_started_at", "source_id", "started_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("sources.id"))
    source_version_id: Mapped[int | None] = mapped_column(ForeignKey("source_versions.id"))
    started_at: Mapped[datetime] = mapped_column(server_default=func.now())
    finished_at: Mapped[datetime | None]
    result: Mapped[str | None]
    rows_added: Mapped[int | None]
    rows_removed: Mapped[int | None]
    error: Mapped[str | None]


class Sponsor(Base):
    """One entry in the register. It has no ID there, so a changed name looks like a new entry."""

    __tablename__ = "sponsors"
    __table_args__ = (
        # Each entry can be on the register once at a time.
        Index(
            "uq_sponsors_listed_entry",
            "name",
            "town",
            "county",
            "type_rating",
            "route",
            unique=True,
            postgresql_where=text("removed_version_id IS NULL"),
        ),
        # Finds similar spellings, exact names and parts of names (pg_trgm).
        Index(
            "ix_sponsors_search_name",
            "search_name",
            postgresql_using="gin",
            postgresql_ops={"search_name": "gin_trgm_ops"},
            postgresql_where=text("removed_version_id IS NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    name: Mapped[str]
    search_name: Mapped[str]
    # Empty text when GOV.UK leaves them blank.
    town: Mapped[str]
    county: Mapped[str]
    type_rating: Mapped[str]
    route: Mapped[str]
    added_version_id: Mapped[int] = mapped_column(ForeignKey("source_versions.id"))
    removed_version_id: Mapped[int | None] = mapped_column(ForeignKey("source_versions.id"))
