import pytest
from sqlalchemy import Engine

from tests.fake_govuk import FakeGovUk


@pytest.fixture
def govuk() -> FakeGovUk:
    return FakeGovUk()


@pytest.fixture
def database(engine: Engine, migrated: object) -> Engine:
    """An engine for a database with every migration applied."""
    return engine
