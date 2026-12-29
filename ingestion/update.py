"""Updates the sponsor register, or goes back to the version before.

Only one update runs at a time, and users see either the old register or the new one, never a mix.
"""

import hashlib
import logging
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Literal

from sqlalchemy import Connection, Engine, func, insert, select, update

from app.db.models import IngestionRun, Source, SourceVersion
from ingestion import sponsors
from ingestion.errors import RejectedError, UpdateError
from ingestion.govuk import Download, GovUkClient
from ingestion.register import read_register

logger = logging.getLogger(__name__)

SOURCE_KEY = "sponsor_register"

Result = Literal["unchanged", "updated", "trial", "busy"]


@dataclass(frozen=True)
class Limits:
    """What counts as a suspicious file. A person can accept one with `--accept`."""

    # The first load has nothing to compare with. The register had 142,000 entries in 2026.
    min_entries: int = 100_000
    # Counts entries that disappear, so it also catches a file where every town changed.
    max_removed: float = 0.05


@dataclass(frozen=True)
class Outcome:
    result: Result
    added: int = 0
    removed: int = 0
    total: int = 0


def update_register(
    engine: Engine,
    client: GovUkClient,
    *,
    limits: Limits | None = None,
    dry_run: bool = False,
    accept: int | None = None,
) -> Outcome:
    """Bring the register up to date.

    `dry_run` reports what would change and saves nothing. `accept` is the ID of a rejected version
    that a person has checked: that exact file skips the limits, but must still be readable.
    """
    limits = limits or Limits()
    with _lock(engine) as lock:
        if lock is None:
            return Outcome("busy")
        source_id, page_url = lock
        if dry_run:
            job = _Job(source_id, None, limits, accept)
            return _load(engine, job, client.download_csv(page_url))

        run_id = _start_run(engine, source_id)
        job = _Job(source_id, run_id, limits, accept)
        file: Download | None = None
        try:
            file = client.download_csv(page_url)
            return _load(engine, job, file)
        except RejectedError as error:
            _record_rejection(engine, source_id, run_id, file, str(error))
            raise
        except BaseException as error:
            _finish_run(engine, run_id, result="failed", error=f"{type(error).__name__}: {error}")
            raise


def roll_back(engine: Engine) -> Outcome:
    """Go back to the version before the live one, and don't load the live one again."""
    with _lock(engine) as lock:
        if lock is None:
            return Outcome("busy")
        source_id, _ = lock
        with engine.begin() as connection:
            live = _live_version(connection, source_id)
            previous = connection.scalar(
                select(func.max(SourceVersion.id)).where(
                    SourceVersion.source_id == source_id,
                    SourceVersion.status == "retired",
                )
            )
            if live is None or previous is None:
                raise UpdateError("There is no earlier version to go back to.")
            changes = sponsors.undo(connection, live.id)
            _set_status(connection, live.id, "rejected")
            _set_status(connection, previous, "live")
        logger.info("Rolled back from version %s to version %s", live.id, previous)
        return _outcome("updated", changes)


@dataclass(frozen=True)
class _Job:
    source_id: int
    run_id: int | None  # None for a trial run
    limits: Limits
    accept: int | None


@dataclass(frozen=True)
class _Version:
    id: int
    content_hash: str
    status: str


@contextmanager
def _lock(engine: Engine) -> Iterator[tuple[int, str] | None]:
    """Hold the source's row, and yield its ID and page. Yields None if another job holds it.

    PostgreSQL releases the row by itself if this process dies.
    """
    with engine.begin() as connection:
        row = connection.execute(
            select(Source.id, Source.page_url)
            .where(Source.key == SOURCE_KEY)
            .with_for_update(key_share=True, skip_locked=True)
        ).one_or_none()
        yield (row.id, row.page_url) if row else None


def _load(engine: Engine, job: _Job, file: Download) -> Outcome:
    """Compare the file with the live version, then switch to it unless this is a trial."""
    content_hash = hashlib.sha256(file.content).hexdigest()
    with engine.begin() as connection:
        live = _live_version(connection, job.source_id)
        if live is not None and live.content_hash == content_hash:
            if job.run_id is not None:
                _finish(connection, job.run_id, result="unchanged")
            return Outcome("unchanged")
        accepted = _check_known_versions(connection, job.source_id, content_hash, job.accept)

        changes = sponsors.stage(connection, read_register(file.content))
        if not accepted:
            _check_limits(changes, job.limits)
        if job.run_id is None:
            return _outcome("trial", changes)  # the staged rows disappear with the transaction

        version_id = _add_version(connection, job.source_id, file, content_hash, "staged")
        sponsors.apply(connection, version_id)
        if live is not None:
            _set_status(connection, live.id, "retired")
        _set_status(connection, version_id, "live")
        _finish(
            connection,
            job.run_id,
            result="updated",
            source_version_id=version_id,
            rows_added=changes.added,
            rows_removed=changes.removed,
        )
    return _outcome("updated", changes)


def _check_known_versions(
    connection: Connection, source_id: int, content_hash: str, accept: int | None
) -> bool:
    """Whether a person accepted this exact file. Refuses one that was rejected before."""
    latest = _latest_with_hash(connection, source_id, content_hash)
    rejected = latest if latest is not None and latest.status == "rejected" else None
    if accept is not None:
        if rejected is None or rejected.id != accept:
            raise UpdateError(f"The file on GOV.UK now isn't rejected version {accept}.")
        return True
    if rejected is not None:
        raise RejectedError(f"This file was already rejected, as version {rejected.id}.")
    return False


def _check_limits(changes: sponsors.Changes, limits: Limits) -> None:
    total = changes.before + changes.added - changes.removed
    if total < limits.min_entries:
        raise RejectedError(f"The file has only {total:,} entries.")
    if changes.removed > changes.before * limits.max_removed:
        raise RejectedError(
            f"{changes.removed:,} of {changes.before:,} entries would disappear, "
            f"more than the {limits.max_removed:.0%} limit."
        )


def _outcome(result: Result, changes: sponsors.Changes) -> Outcome:
    total = changes.before + changes.added - changes.removed
    return Outcome(result, added=changes.added, removed=changes.removed, total=total)


def _live_version(connection: Connection, source_id: int) -> _Version | None:
    row = connection.execute(
        select(SourceVersion.id, SourceVersion.content_hash, SourceVersion.status).where(
            SourceVersion.source_id == source_id, SourceVersion.status == "live"
        )
    ).one_or_none()
    return _Version(*row) if row else None


def _latest_with_hash(connection: Connection, source_id: int, content_hash: str) -> _Version | None:
    row = connection.execute(
        select(SourceVersion.id, SourceVersion.content_hash, SourceVersion.status)
        .where(SourceVersion.source_id == source_id, SourceVersion.content_hash == content_hash)
        .order_by(SourceVersion.id.desc())
        .limit(1)
    ).one_or_none()
    return _Version(*row) if row else None


def _add_version(
    connection: Connection, source_id: int, file: Download, content_hash: str, status: str
) -> int:
    return connection.execute(
        insert(SourceVersion)
        .values(
            source_id=source_id,
            content_hash=content_hash,
            file_url=file.url,
            published_on=file.published_on,
            status=status,
        )
        .returning(SourceVersion.id)
    ).scalar_one()


def _set_status(connection: Connection, version_id: int, status: str) -> None:
    connection.execute(
        update(SourceVersion).where(SourceVersion.id == version_id).values(status=status)
    )


def _start_run(engine: Engine, source_id: int) -> int:
    with engine.begin() as connection:
        # We hold the lock, so a run without a result belongs to a job that died.
        connection.execute(
            update(IngestionRun)
            .where(IngestionRun.source_id == source_id, IngestionRun.finished_at.is_(None))
            .values(finished_at=func.now(), result="failed", error="Stopped before it finished.")
        )
        return connection.execute(
            insert(IngestionRun).values(source_id=source_id).returning(IngestionRun.id)
        ).scalar_one()


def _finish(connection: Connection, run_id: int, **values: object) -> None:
    connection.execute(
        update(IngestionRun)
        .where(IngestionRun.id == run_id)
        # now() would be when the transaction began, before the load.
        .values(finished_at=func.clock_timestamp(), **values)
    )


def _finish_run(engine: Engine, run_id: int, **values: object) -> None:
    with engine.begin() as connection:
        _finish(connection, run_id, **values)


def _record_rejection(
    engine: Engine, source_id: int, run_id: int, file: Download | None, reason: str
) -> None:
    """Keep a record of the rejected file, once, so a person can look at it and accept it."""
    assert file is not None  # noqa: S101 - only a downloaded file can be rejected
    content_hash = hashlib.sha256(file.content).hexdigest()
    with engine.begin() as connection:
        known = _latest_with_hash(connection, source_id, content_hash)
        if known is not None and known.status == "rejected":
            version_id = known.id
        else:
            version_id = _add_version(connection, source_id, file, content_hash, "rejected")
        _finish(connection, run_id, result="rejected", source_version_id=version_id, error=reason)
    logger.error("Rejected as version %s: %s", version_id, reason)
