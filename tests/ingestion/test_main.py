from collections.abc import Iterator

import pytest
from sqlalchemy import Engine

from app.core.config import get_settings
from ingestion.__main__ import main
from tests.ingestion.conftest import FakeGovUk


@pytest.fixture(autouse=True)
def use_test_database(
    database: Engine, empty_database_url: str, monkeypatch: pytest.MonkeyPatch
) -> Iterator[None]:
    monkeypatch.setenv("DATABASE_URL", empty_database_url)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_a_rejected_file_exits_with_1(govuk: FakeGovUk, capsys: pytest.CaptureFixture[str]) -> None:
    # The sample file is far smaller than the real register.
    assert main(["update"], govuk.client()) == 1
    assert "Not updated: The file has only 9 entries." in capsys.readouterr().err


def test_a_good_update_exits_with_0(govuk: FakeGovUk, capsys: pytest.CaptureFixture[str]) -> None:
    main(["update"], govuk.client())

    assert main(["update", "--accept", "1"], govuk.client()) == 0
    assert "Done: 9 added and 0 removed, leaving 9." in capsys.readouterr().out
    assert main(["update"], govuk.client()) == 0
    assert "Already up to date." in capsys.readouterr().out


def test_rollback_without_an_earlier_version_exits_with_1() -> None:
    assert main(["rollback"]) == 1


def test_a_command_is_required() -> None:
    with pytest.raises(SystemExit):
        main([])
