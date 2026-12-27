"""The raw archive: every sansad.in response, saved before it is read, unless it only
repeats the one before it (ADR 0003)."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Engine, insert, select

from doge.db import raw_response
from doge.sansad import Response


class RawArchive:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def save(self, response: Response, fetched_at: datetime) -> None:
        """Saves the answer, unless the last one saved for the same URL has the same status
        and body, byte for byte.

        So a row's `fetched_at` is when its answer was first seen, and the answer stood until
        the URL's next row. An answer that changes and later changes back is saved each time.
        A repeat leaves no trace here: `record_source` and `photo` keep when each record was
        last fetched. Two loaders running at once can both save the same answer, which costs
        only the extra row.
        """
        # `url` has no index: this reads the table's rows, but not their large bodies, which
        # Postgres keeps apart. It compares two bodies only when they are the same length.
        latest = (
            select(raw_response.c.status, raw_response.c.body)
            .where(raw_response.c.url == response.url)
            .order_by(raw_response.c.id.desc())
            .limit(1)
            .subquery()
        )
        repeated = select(latest.c.status).where(latest.c.status == response.status, latest.c.body == response.body)
        with self.engine.begin() as connection:
            if connection.execute(repeated).first() is not None:
                return
            connection.execute(
                insert(raw_response).values(
                    url=response.url, fetched_at=fetched_at, status=response.status, body=response.body
                )
            )
