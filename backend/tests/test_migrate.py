"""Bringing a database to the latest migration, when a container starts and by hand."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, inspect, text

from doge import migrate
from doge.db import metadata
from doge.migrate import MIGRATION_LOCK, MIGRATIONS, at_head, ensure_head, latest_revision

MIGRATE = [sys.executable, "-m", "doge.migrate"]
# Exits 0 if starting the API imported Alembic, and 1 if it did not.
START_API = [sys.executable, "-c", "import sys, doge.main; sys.exit('alembic' not in sys.modules)"]


@pytest.fixture
def unmigrated(engine: Engine) -> Engine:
    """A database no migration has run on."""
    with engine.begin() as connection:
        connection.execute(text("DROP SCHEMA public CASCADE"))
        connection.execute(text("CREATE SCHEMA public"))
    return engine


@pytest.fixture
def no_upgrade(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(database_url: str) -> None:
        raise AssertionError("upgraded a database that is at the latest migration")

    monkeypatch.setattr(migrate, "upgrade", refuse)


def alembic_config(engine: Engine) -> Config:
    config = Config()
    config.set_main_option("script_location", str(MIGRATIONS))
    config.set_main_option("sqlalchemy.url", url(engine).replace("%", "%%"))
    return config


def url(engine: Engine) -> str:
    return engine.url.render_as_string(hide_password=False)


def environment(engine: Engine, **more: str) -> dict[str, str]:
    return {**os.environ, "DATABASE_URL": url(engine), **more}


def tables(engine: Engine) -> set[str]:
    return set(inspect(engine).get_table_names()) - {"alembic_version"}


def version_file(versions: Path, revision: str, down_revision: str) -> None:
    (versions / f"{revision}.py").write_text(f'revision = "{revision}"\ndown_revision = {down_revision}\n')


def test_an_empty_database_is_brought_to_the_latest_migration(unmigrated: Engine) -> None:
    assert not at_head(unmigrated)

    ensure_head(unmigrated)

    assert at_head(unmigrated)
    assert tables(unmigrated) == set(metadata.tables)


def test_a_database_behind_is_brought_to_the_latest_migration(engine: Engine) -> None:
    command.downgrade(alembic_config(engine), "-1")
    assert not at_head(engine)

    ensure_head(engine)

    assert at_head(engine)
    assert tables(engine) == set(metadata.tables)


def test_a_database_with_an_empty_version_table_is_not_at_head(unmigrated: Engine) -> None:
    command.ensure_version(alembic_config(unmigrated))
    assert not at_head(unmigrated)

    ensure_head(unmigrated)

    assert at_head(unmigrated)


@pytest.mark.usefixtures("no_upgrade")
def test_a_database_at_the_latest_migration_is_left_alone(engine: Engine) -> None:
    ensure_head(engine)


def test_the_api_starts_without_alembic_when_there_is_nothing_to_migrate(engine: Engine) -> None:
    assert subprocess.run(START_API, env=environment(engine)).returncode == 1


def test_the_api_migrates_its_database_as_it_starts(unmigrated: Engine) -> None:
    assert subprocess.run(START_API, env=environment(unmigrated)).returncode == 0
    assert at_head(unmigrated)


def test_the_api_leaves_migrating_to_a_deployment_that_says_so(unmigrated: Engine) -> None:
    assert subprocess.run(START_API, env=environment(unmigrated, DOGE_MIGRATE_ON_START="0")).returncode == 1
    assert tables(unmigrated) == set()


def test_processes_that_migrate_at_once_take_turns(unmigrated: Engine) -> None:
    waiting = text(
        "SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND objid = :key AND NOT granted"
        " AND database = (SELECT oid FROM pg_database WHERE datname = current_database())"
    )
    with unmigrated.connect() as connection:
        # Holding the lock until all three wait for it makes them start migrating together.
        connection.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": MIGRATION_LOCK})
        processes = [subprocess.Popen(MIGRATE, env=environment(unmigrated)) for _ in range(3)]
        try:
            deadline = time.monotonic() + 30
            while connection.scalar(waiting, {"key": MIGRATION_LOCK}) != len(processes):
                assert time.monotonic() < deadline, "the processes did not wait for the lock"
                time.sleep(0.05)
            connection.rollback()
            assert [process.wait(timeout=30) for process in processes] == [0, 0, 0]
        finally:
            for process in processes:
                process.kill()
                process.wait()

    assert at_head(unmigrated)
    assert tables(unmigrated) == set(metadata.tables)


def test_the_latest_revision_is_the_one_alembic_finds(engine: Engine) -> None:
    scripts = ScriptDirectory.from_config(alembic_config(engine))
    assert [latest_revision(MIGRATIONS / "versions")] == scripts.get_heads()


def test_a_merge_follows_every_migration_it_merges(tmp_path: Path) -> None:
    version_file(tmp_path, "1", "None")
    version_file(tmp_path, "2a", '"1"')
    version_file(tmp_path, "2b", '"1"')
    assert latest_revision(tmp_path) is None  # Two heads: Alembic says so, and stops.

    version_file(tmp_path, "3", '("2a", "2b")')
    assert latest_revision(tmp_path) == "3"


@pytest.mark.parametrize(
    "unclear",
    [
        'revision = "2"',
        'revision = "2"\ndown_revision = previous()',
        'revision = "2"\ndown_revision = (\n    "1",\n)',
        'revision = "1"\ndown_revision = None',
    ],
    ids=["no down_revision", "not a literal", "over several lines", "the same revision twice"],
)
def test_migrations_it_cannot_read_are_left_to_alembic(tmp_path: Path, unclear: str) -> None:
    version_file(tmp_path, "1", "None")
    (tmp_path / "unclear.py").write_text(unclear + "\n")
    assert latest_revision(tmp_path) is None


def test_no_migrations_is_left_to_alembic(tmp_path: Path) -> None:
    assert latest_revision(tmp_path) is None
