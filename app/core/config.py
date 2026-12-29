"""Application settings, loaded from environment variables (and `.env` in local dev)."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import make_url
from sqlalchemy.exc import ArgumentError

Environment = Literal["local", "test", "production"]
LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]

# Hosts such as Neon give plain postgresql:// addresses, which SQLAlchemy would open with
# psycopg2. This app installs psycopg 3.
_DRIVER = "postgresql+psycopg"
_ACCEPTED_SCHEMES = {"postgres", "postgresql", _DRIVER}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        # Otherwise a mistake in DATABASE_URL would print the password in the error.
        hide_input_in_errors=True,
    )

    app_name: str = "UK Visa Sponsorship Assistant"
    app_version: str = "0.1.0"
    environment: Environment = "local"

    # Required: there is no default, so the app stops at startup when it's missing.
    database_url: SecretStr

    # Give up on an unreachable database after this long, instead of hanging.
    database_connect_timeout_seconds: int = Field(default=5, ge=1)

    log_level: LogLevel = "INFO"
    log_json: bool = True

    # Defaults to on everywhere except production.
    enable_docs: bool | None = None

    # Requests a minute to everything that uses the database.
    rate_limit_per_visitor: int = Field(default=60, ge=1)
    rate_limit_in_total: int = Field(default=300, ge=1)
    # Behind a proxy, the header holding the visitor's address. Only use one that the proxy always
    # overwrites: otherwise anyone can send a different address each time and avoid the limit.
    client_ip_header: str | None = None

    @property
    def docs_enabled(self) -> bool:
        if self.enable_docs is not None:
            return self.enable_docs
        return self.environment != "production"

    @field_validator("database_url")
    @classmethod
    def _use_psycopg_3(cls, value: SecretStr) -> SecretStr:
        try:
            url = make_url(value.get_secret_value())
        except (ArgumentError, ValueError):
            raise ValueError("must look like postgresql://user:password@host:5432/name") from None
        if url.drivername not in _ACCEPTED_SCHEMES or not url.host or not url.database:
            raise ValueError("must look like postgresql://user:password@host:5432/name")
        return SecretStr(url.set(drivername=_DRIVER).render_as_string(hide_password=False))


@lru_cache
def get_settings() -> Settings:
    return Settings()
