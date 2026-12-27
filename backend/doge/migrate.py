"""Bring a database to the latest schema: `python -m doge.migrate` (reads DATABASE_URL).

Most starts find nothing to do, so `ensure_head` asks the database first, and imports Alembic,
which takes far longer than asking, only when there may be something to migrate."""

from __future__ import annotations

import ast
import os
import re
from pathlib import Path

from psycopg.errors import UndefinedTable
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import ProgrammingError

MIGRATIONS = Path(__file__).resolve().parent.parent / "migrations"

# The Postgres advisory lock held while migrating: any fixed number, the same in every process.
MIGRATION_LOCK = 543_018

# A migration's `revision = "0002"` and `down_revision = "0001"`, as script.py.mako writes them.
NAMED = re.compile(r"^(revision|down_revision)\b[^=\n]*=(.+)$", re.MULTILINE)


def ensure_head(engine: Engine) -> None:
    """Brings the engine's database to the latest migration, if it is not there already."""
    if not at_head(engine):
        upgrade(engine.url.render_as_string(hide_password=False))


def at_head(engine: Engine) -> bool:
    """Whether the database is at the latest migration. False when only Alembic can tell:
    its upgrade then does the work, or says what is wrong."""
    head = latest_revision(MIGRATIONS / "versions")
    if head is None:
        return False
    try:
        with engine.connect() as connection:
            return connection.scalars(text("SELECT version_num FROM alembic_version")).all() == [head]
    except ProgrammingError as error:
        if isinstance(error.orig, UndefinedTable):
            return False  # No migration has ever run on it.
        raise


def latest_revision(versions: Path) -> str | None:
    """The one migration that no other follows, read from the files without running them, as
    they import Alembic. None if there isn't exactly one, or a file can't be read this way."""
    revisions: list[str] = []
    followed: set[str] = set()
    for file in versions.glob("*.py"):
        try:
            named = {name: ast.literal_eval(value.strip()) for name, value in NAMED.findall(file.read_text("utf-8"))}
            revisions.append(named["revision"])
            down = named["down_revision"]
        except (KeyError, SyntaxError, ValueError):
            return None
        followed.update([down] if isinstance(down, str) else down or [])
    heads = [revision for revision in revisions if revision not in followed]
    return heads[0] if len(heads) == 1 and len(set(revisions)) == len(revisions) else None


def upgrade(database_url: str) -> None:
    """Runs the migrations the database has not had. Processes that do this at the same time
    take turns (migrations/env.py)."""
    from alembic import command
    from alembic.config import Config

    config = Config()
    config.set_main_option("script_location", str(MIGRATIONS))
    config.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))
    command.upgrade(config, "head")


if __name__ == "__main__":
    ensure_head(create_engine(os.environ["DATABASE_URL"]))
