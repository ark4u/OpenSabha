"""Alembic runs this to apply migrations; doge.migrate.upgrade sets the database URL."""

from __future__ import annotations

from alembic import context
from sqlalchemy import create_engine, text

from doge.migrate import MIGRATION_LOCK

url = context.config.get_main_option("sqlalchemy.url")
assert url, "set sqlalchemy.url, as doge.migrate.upgrade does"

engine = create_engine(url)
with engine.connect() as connection:
    context.configure(connection=connection)
    with context.begin_transaction():
        # Containers that start together take turns: each waits here for the one before it to
        # commit, and only then reads which migrations are left. Postgres frees the lock when
        # the transaction ends, however it ends. A migration that uses autocommit_block() ends
        # it early, and must be safe to run twice at once from there on.
        connection.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": MIGRATION_LOCK})
        context.run_migrations()
engine.dispose()
