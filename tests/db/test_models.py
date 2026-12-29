"""The rules the database itself enforces."""

from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import Connection
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import IngestionRun, Source, SourceVersion


@pytest.fixture
def session(migrated: Connection) -> Session:
    return Session(migrated)


@pytest.fixture
def source(session: Session) -> Source:
    return _add_source(session, "sponsor_register")


def _add_source(session: Session, key: str, **changes: Any) -> Source:
    values = {"key": key, "name": key, "page_url": "https://www.gov.uk/x", "kind": "register"}
    source = Source(**(values | changes))
    session.add(source)
    session.flush()
    return source


def _add_version(session: Session, source: Source, status: str) -> SourceVersion:
    version = SourceVersion(
        source_id=source.id, content_hash="abc", file_url="https://www.gov.uk/x", status=status
    )
    session.add(version)
    session.flush()
    return version


def test_defaults(session: Session, source: Source) -> None:
    session.refresh(source)

    assert (source.max_age_hours, source.enabled) == (24, True)


def test_a_source_cannot_have_two_live_versions(session: Session, source: Source) -> None:
    _add_version(session, source, "live")

    with pytest.raises(IntegrityError, match="uq_source_versions_one_live"):
        _add_version(session, source, "live")


def test_each_source_has_its_own_live_version(session: Session, source: Source) -> None:
    _add_version(session, source, "live")
    _add_version(session, source, "retired")
    _add_version(session, source, "retired")

    _add_version(session, _add_source(session, "guidance", kind="guidance"), "live")


@pytest.mark.parametrize(
    ("changes", "constraint"),
    [
        ({"kind": "blog"}, "ck_sources_kind"),
        ({"max_age_hours": 0}, "ck_sources_max_age_hours"),
        ({"key": "sponsor_register"}, "uq_sources_key"),
    ],
)
@pytest.mark.usefixtures("source")
def test_bad_sources_are_refused(
    session: Session, changes: dict[str, Any], constraint: str
) -> None:
    with pytest.raises(IntegrityError, match=constraint):
        _add_source(session, **({"key": "other"} | changes))


def test_a_running_update_has_no_result(session: Session, source: Source) -> None:
    run = IngestionRun(source_id=source.id)
    session.add(run)
    session.flush()

    run.result = "unchanged"
    with pytest.raises(IntegrityError, match="ck_ingestion_runs_finished_has_result"):
        session.flush()


def test_a_finished_update_has_a_result(session: Session, source: Source) -> None:
    session.add(
        IngestionRun(source_id=source.id, finished_at=datetime.now(UTC), result="unchanged")
    )
    session.flush()
