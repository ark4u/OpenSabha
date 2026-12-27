"""The migrations against a real Postgres."""

from __future__ import annotations

import hashlib

from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, text

from doge.db import metadata
from doge.migrate import MIGRATIONS


def _indexes(engine: Engine) -> dict[str, str]:
    """Every index in the database, by name, as Postgres defines it."""
    with engine.connect() as connection:
        rows = connection.execute(text("SELECT indexname, indexdef FROM pg_indexes WHERE schemaname = 'public'"))
        return {row.indexname: row.indexdef for row in rows}


def test_perf_indexes_match_doge_db_and_can_be_undone(engine: Engine) -> None:
    config = Config()
    config.set_main_option("script_location", str(MIGRATIONS))
    config.set_main_option("sqlalchemy.url", engine.url.render_as_string(hide_password=False).replace("%", "%%"))
    declared = [index for table in metadata.tables.values() for index in table.indexes]
    migrated = _indexes(engine)

    command.downgrade(config, "0009")
    before = _indexes(engine)
    added = {name: definition for name, definition in migrated.items() if name not in before}
    assert set(added) == {index.name for index in declared}
    assert before == {name: definition for name, definition in migrated.items() if name not in added}

    # Created from doge.db instead, they are the same indexes.
    with engine.begin() as connection:
        for index in declared:
            index.create(connection)
    assert _indexes(engine) == migrated
    with engine.begin() as connection:
        for index in declared:
            index.drop(connection)

    command.upgrade(config, "head")
    assert _indexes(engine) == migrated


def test_photo_etag_column_is_generated_and_can_be_undone(engine: Engine) -> None:
    config = Config()
    config.set_main_option("script_location", str(MIGRATIONS))
    config.set_main_option("sqlalchemy.url", engine.url.render_as_string(hide_password=False).replace("%", "%%"))

    command.downgrade(config, "0010")
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO photo (url, media_type, content, fetched_at) "
                "VALUES ('https://sansad.in/p.jpg', 'image/jpeg', :b, '2026-12-18T09:00:00+05:30')"
            ),
            {"b": b"abc"},
        )
    command.upgrade(config, "head")
    with engine.connect() as connection:
        etag = connection.execute(text("SELECT etag FROM photo WHERE url = 'https://sansad.in/p.jpg'")).scalar_one()

    assert etag == hashlib.sha256(b"abc").hexdigest()[:32]

    with engine.begin() as connection:
        connection.execute(
            text("UPDATE photo SET content = :b WHERE url = 'https://sansad.in/p.jpg'"),
            {"b": b"xyz"},
        )
        updated = connection.execute(text("SELECT etag FROM photo WHERE url = 'https://sansad.in/p.jpg'")).scalar_one()
    assert updated == hashlib.sha256(b"xyz").hexdigest()[:32]

    command.downgrade(config, "0010")
    with engine.connect() as connection:
        cols = connection.execute(
            text("SELECT column_name FROM information_schema.columns WHERE table_name = 'photo'")
        ).scalars().all()
    assert "etag" not in cols
    with engine.begin() as connection:
        connection.execute(text("DELETE FROM photo WHERE url = 'https://sansad.in/p.jpg'"))
    command.upgrade(config, "head")
