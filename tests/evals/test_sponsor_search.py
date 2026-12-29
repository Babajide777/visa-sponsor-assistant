from pathlib import Path

import pytest
from sqlalchemy import Engine

from app.core.config import get_settings
from evals.sponsor_search import SEARCHES, evaluate, main


@pytest.mark.usefixtures("loaded")
def test_report(engine: Engine, tmp_path: Path) -> None:
    searches = tmp_path / "searches.csv"
    searches.write_text(
        "search,expected,kind\n"
        "acme bakry,Acme Bakery Ltd,typing mistake\n"
        "old rules,Acme Bakery Ltd,a miss\n"
        "acme,,should match nothing\n"
        "gone,Gone Ltd,no longer listed\n"
        "zzyzx,,no such employer\n",
        encoding="utf-8",
    )

    report = evaluate(engine, searches, repeats=1)

    assert (report.found, report.expected, len(report.misses)) == (1, 2, 2)
    assert report.not_listed == ["Gone Ltd"]
    assert not report.passed


@pytest.mark.usefixtures("loaded")
def test_fails_when_nothing_could_be_measured(
    empty_database_url: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("DATABASE_URL", empty_database_url)
    get_settings.cache_clear()
    try:
        assert main() == 1  # none of the real employers are in the sample register
    finally:
        get_settings.cache_clear()
    assert "Not on the register now: Tesco Stores Limited" in capsys.readouterr().out


def test_the_search_list_has_about_50_different_searches() -> None:
    lines = SEARCHES.read_text(encoding="utf-8").splitlines()[1:]

    assert len({line.split(",")[0] for line in lines}) == len(lines) == 50
