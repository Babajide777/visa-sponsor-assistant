import pytest
from pydantic import SecretStr, ValidationError

from app.core.config import Settings, get_settings
from app.main import create_app


@pytest.fixture(autouse=True)
def no_developer_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ignore whatever the developer has in .env and in their shell."""
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("ENABLE_DOCS", raising=False)


def test_app_refuses_to_start_without_a_database_url() -> None:
    get_settings.cache_clear()

    with pytest.raises(ValidationError, match="database_url"):
        create_app()


@pytest.mark.parametrize("scheme", ["postgres", "postgresql", "postgresql+psycopg"])
def test_database_url_always_uses_psycopg_3(scheme: str) -> None:
    settings = Settings(
        database_url=SecretStr(f"{scheme}://me:p%40ss@db:5432/visa?sslmode=require")
    )

    assert settings.database_url.get_secret_value() == (
        "postgresql+psycopg://me:p%40ss@db:5432/visa?sslmode=require"
    )


@pytest.mark.parametrize(
    "url",
    [
        "",
        "hunter2",
        "mysql://me:hunter2@db/visa",
        "postgresql://me:hunter2@db",
        "postgresql://me:hunter2@db:port/visa",
    ],
)
def test_bad_database_url_is_refused_without_printing_it(url: str) -> None:
    with pytest.raises(ValidationError, match="must look like") as error:
        Settings(database_url=SecretStr(url))

    assert "hunter2" not in str(error.value)


def test_docs_can_be_switched_on_in_production() -> None:
    url = SecretStr("postgresql://me:x@db/visa")

    assert Settings(environment="production", database_url=url, enable_docs=True).docs_enabled
