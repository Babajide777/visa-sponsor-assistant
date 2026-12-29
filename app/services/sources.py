"""Which version of each source is live, and how fresh it is."""

from typing import Any

from sqlalchemy import Connection, Select, and_, func, or_, select

from app.core.exceptions import DataNotLoadedError
from app.db.models import IngestionRun, Source, SourceVersion
from app.schemas.sources import SourceInfo


def list_sources(connection: Connection) -> list[SourceInfo]:
    rows = connection.execute(_source_query().order_by(Source.key)).mappings()
    return [SourceInfo.model_validate(dict(row)) for row in rows]


def get_loaded_source(connection: Connection, key: str) -> SourceInfo:
    row = connection.execute(_source_query().where(Source.key == key)).mappings().one_or_none()
    if row is None or row["version"] is None:
        raise DataNotLoadedError("This data hasn't been loaded yet. Try again later.")
    return SourceInfo.model_validate(dict(row))


def _source_query() -> Select[*tuple[Any, ...]]:
    # A rejected or failed update isn't a successful check: GOV.UK may have newer data.
    checked_at = (
        select(func.max(IngestionRun.finished_at))
        .where(
            IngestionRun.source_id == Source.id,
            IngestionRun.result.in_(["unchanged", "updated"]),
        )
        .scalar_subquery()
    )
    too_old = checked_at < func.now() - func.make_interval(0, 0, 0, 0, Source.max_age_hours)
    return (
        select(
            Source.key,
            Source.name,
            Source.page_url.label("url"),
            SourceVersion.id.label("version"),
            SourceVersion.published_on,
            checked_at.label("checked_at"),
            or_(checked_at.is_(None), too_old).label("is_stale"),
        )
        .outerjoin(
            SourceVersion,
            and_(SourceVersion.source_id == Source.id, SourceVersion.status == "live"),
        )
        .where(Source.enabled)
    )
