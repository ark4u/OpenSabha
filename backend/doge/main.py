"""The read API as uvicorn serves it: `uvicorn doge.main:app` (reads DATABASE_URL,
and DOGE_FIXED_NOW only in browser tests). It first brings the database to the latest
migration, unless DOGE_MIGRATE_ON_START=0, for deployments that migrate in a step of their own."""

from __future__ import annotations

import os

from doge.api import create_app
from doge.clock import clock_from_env
from doge.db import make_engine
from doge.migrate import ensure_head

engine = make_engine(os.environ["DATABASE_URL"])
if os.environ.get("DOGE_MIGRATE_ON_START") != "0":
    ensure_head(engine)
app = create_app(engine, clock_from_env(os.environ.get("DOGE_FIXED_NOW")))
