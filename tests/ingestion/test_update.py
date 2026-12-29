"""Updates against a real database, with GOV.UK replaced by a stand-in."""

from collections.abc import Callable
from typing import Any

import httpx2
import pytest
from sqlalchemy import Engine, text

from ingestion import sponsors
from ingestion.errors import RejectedError, UpdateError
from ingestion.update import Limits, Outcome, roll_back, update_register
from tests.ingestion.conftest import FakeGovUk, entries

LIMITS = Limits(min_entries=5, max_removed=0.2)
TEN = [f"Employer {number}" for number in range(10)]


@pytest.fixture
def run(database: Engine, govuk: FakeGovUk) -> Callable[..., Outcome]:
    def _run(**options: Any) -> Outcome:
        return update_register(database, govuk.client(), limits=LIMITS, **options)

    return _run


def _rows(database: Engine, query: str) -> list[tuple[Any, ...]]:
    with database.connect() as connection:
        return [tuple(row) for row in connection.execute(text(query))]


def _listed(database: Engine) -> set[str]:
    rows = _rows(database, "SELECT name FROM sponsors WHERE removed_version_id IS NULL")
    return {name for (name,) in rows}


def _versions(database: Engine) -> list[str]:
    return [
        status for (status,) in _rows(database, "SELECT status FROM source_versions ORDER BY id")
    ]


def _results(database: Engine) -> list[str]:
    return [
        result for (result,) in _rows(database, "SELECT result FROM ingestion_runs ORDER BY id")
    ]


def test_first_load(run: Callable[..., Outcome], database: Engine) -> None:
    assert run() == Outcome("updated", added=9, removed=0, total=9)

    assert _rows(database, "SELECT status, published_on::text FROM source_versions") == [
        ("live", "2026-12-24")
    ]
    assert _rows(
        database,
        "SELECT result, rows_added, rows_removed, source_version_id, finished_at > started_at "
        "FROM ingestion_runs",
    ) == [("updated", 9, 0, 1, True)]
    assert _rows(database, "SELECT search_name, town FROM sponsors WHERE name LIKE 'BOB%'") == [
        ("bobs kitchen bobs", "Hull")
    ]


def test_the_same_file_twice_changes_nothing(run: Callable[..., Outcome], database: Engine) -> None:
    run()

    assert run() == Outcome("unchanged")
    assert run(dry_run=True) == Outcome("unchanged")
    assert _versions(database) == ["live"]
    assert _results(database) == ["updated", "unchanged"]


def test_only_differences_are_written(
    run: Callable[..., Outcome], database: Engine, govuk: FakeGovUk
) -> None:
    govuk.publish(*entries(TEN))
    run()
    govuk.publish(*entries([*TEN[1:], "Newcomer"]))

    assert run() == Outcome("updated", added=1, removed=1, total=10)

    assert _listed(database) == {*TEN[1:], "Newcomer"}
    assert _versions(database) == ["retired", "live"]
    assert _rows(
        database,
        "SELECT name, added_version_id, removed_version_id FROM sponsors "
        "WHERE added_version_id = 2 OR removed_version_id = 2 ORDER BY id",
    ) == [("Employer 0", 1, 2), ("Newcomer", 2, None)]


def test_an_employer_can_leave_and_come_back(
    run: Callable[..., Outcome], database: Engine, govuk: FakeGovUk
) -> None:
    for names in (TEN, TEN[1:], TEN):
        govuk.publish(*entries(names))
        run()

    assert _versions(database) == ["retired", "retired", "live"]
    assert _rows(
        database,
        "SELECT added_version_id, removed_version_id FROM sponsors "
        "WHERE name = 'Employer 0' ORDER BY id",
    ) == [(1, 2), (3, None)]


def test_a_trial_run_saves_nothing(run: Callable[..., Outcome], database: Engine) -> None:
    assert run(dry_run=True) == Outcome("trial", added=9, removed=0, total=9)

    assert (_listed(database), _versions(database), _results(database)) == (set(), [], [])


@pytest.mark.parametrize(
    ("lines", "message"),
    [
        (entries(TEN[3:]), "3 of 10 entries would disappear, more than the 20% limit"),
        (entries(TEN[:2]), "only 2 entries"),
        ([], "only 0 entries"),
        ([line.replace("London", "LONDON") for line in entries(TEN)], "10 of 10 entries"),
        (["Acme,London"], "Row 2 has 2 columns"),
    ],
)
def test_a_suspicious_file_is_rejected(
    run: Callable[..., Outcome],
    database: Engine,
    govuk: FakeGovUk,
    lines: list[str],
    message: str,
) -> None:
    govuk.publish(*entries(TEN))
    run()
    govuk.publish(*lines)

    with pytest.raises(RejectedError, match=message):
        run()

    assert _listed(database) == set(TEN)
    assert _versions(database) == ["live", "rejected"]
    assert _rows(
        database, "SELECT result, source_version_id, error IS NULL FROM ingestion_runs WHERE id = 2"
    ) == [("rejected", 2, False)]


def test_a_rejected_file_keeps_failing_until_a_person_accepts_it(
    run: Callable[..., Outcome], database: Engine, govuk: FakeGovUk
) -> None:
    govuk.publish(*entries(TEN))
    run()
    govuk.publish(*entries(TEN[3:]))
    with pytest.raises(RejectedError):
        run()

    with pytest.raises(RejectedError, match="already rejected, as version 2"):
        run()
    assert _versions(database) == ["live", "rejected"]  # recorded once
    with pytest.raises(UpdateError, match="isn't rejected version 1"):
        run(accept=1)

    assert run(accept=2) == Outcome("updated", added=0, removed=3, total=7)
    assert _listed(database) == set(TEN[3:])
    assert run() == Outcome("unchanged")


def test_accepting_does_not_allow_an_unreadable_file(
    run: Callable[..., Outcome], govuk: FakeGovUk
) -> None:
    govuk.publish("Acme,London")
    with pytest.raises(RejectedError):
        run()

    with pytest.raises(RejectedError, match="Row 2 has 2 columns"):
        run(accept=1)


def test_a_crash_in_the_middle_leaves_the_live_data_alone(
    run: Callable[..., Outcome],
    database: Engine,
    govuk: FakeGovUk,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    govuk.publish(*entries(TEN))
    run()
    govuk.publish(*entries([*TEN[1:], "Newcomer"]))
    real_apply = sponsors.apply

    def _apply_then_crash(*arguments: Any) -> None:
        real_apply(*arguments)
        raise RuntimeError("power cut")

    monkeypatch.setattr(sponsors, "apply", _apply_then_crash)
    with pytest.raises(RuntimeError):
        run()

    assert _listed(database) == set(TEN)
    assert _versions(database) == ["live"]
    assert _rows(database, "SELECT result, error FROM ingestion_runs WHERE id = 2") == [
        ("failed", "RuntimeError: power cut")
    ]
    monkeypatch.undo()
    assert run().result == "updated"


def test_a_failed_download_is_recorded(
    run: Callable[..., Outcome], database: Engine, govuk: FakeGovUk
) -> None:
    govuk.answer_with(httpx2.Response(404))

    with pytest.raises(UpdateError):
        run()

    assert _results(database) == ["failed"]


def test_a_run_that_died_is_closed_by_the_next_one(
    run: Callable[..., Outcome], database: Engine
) -> None:
    with database.begin() as connection:
        connection.execute(text("INSERT INTO ingestion_runs (source_id) VALUES (1)"))

    run()

    assert _results(database) == ["failed", "updated"]


def test_a_second_job_stops_while_the_first_is_running(
    run: Callable[..., Outcome], database: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    real_apply = sponsors.apply
    others: list[Outcome] = []

    def _start_others_then_apply(*arguments: Any) -> None:
        others.extend([run(), roll_back(database)])
        real_apply(*arguments)

    monkeypatch.setattr(sponsors, "apply", _start_others_then_apply)

    assert run().result == "updated"
    assert others == [Outcome("busy"), Outcome("busy")]
    assert _results(database) == ["updated"]


def test_rollback_restores_the_earlier_version(
    run: Callable[..., Outcome], database: Engine, govuk: FakeGovUk
) -> None:
    govuk.publish(*entries(TEN))
    run()
    govuk.publish(*entries([*TEN[1:], "Newcomer"]))
    run()

    assert roll_back(database) == Outcome("updated", added=1, removed=1, total=10)

    assert _listed(database) == set(TEN)
    assert _versions(database) == ["live", "rejected"]
    with pytest.raises(RejectedError, match="already rejected, as version 2"):
        run()  # the scheduled job must not bring the bad version back
    assert run(accept=2).result == "updated"
    assert _listed(database) == {*TEN[1:], "Newcomer"}


def test_rollback_needs_an_earlier_version(run: Callable[..., Outcome], database: Engine) -> None:
    run()

    with pytest.raises(UpdateError, match="no earlier version"):
        roll_back(database)
    assert _versions(database) == ["live"]
