"""Database connections."""

from sqlalchemy import Engine, create_engine

from app.core.config import Settings


def make_engine(settings: Settings) -> Engine:
    """Create the connection pool. Nothing connects until the first query."""
    return create_engine(
        settings.database_url.get_secret_value(),
        # Test each connection before using it: hosted databases close idle ones.
        pool_pre_ping=True,
        connect_args={"connect_timeout": settings.database_connect_timeout_seconds},
        # Keep query values, which can be personal, out of error messages and logs.
        hide_parameters=True,
    )
