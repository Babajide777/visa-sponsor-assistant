"""Runs migrations against DATABASE_URL, or against the connection a test passes in."""

from alembic import context
from sqlalchemy import Connection

from app.core.config import get_settings
from app.db.engine import make_engine
from app.db.models import Base


def run(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    raise SystemExit("Offline mode isn't supported. Run migrations against a database.")

existing: Connection | None = context.config.attributes.get("connection")
if existing is not None:
    run(existing)
else:
    engine = make_engine(get_settings())
    with engine.connect() as new_connection:
        run(new_connection)
    engine.dispose()
