"""The sansad.in client starts its requests at least 2 seconds apart without waiting
longer than that takes, and what it needs only for asking is not loaded before it asks."""

from __future__ import annotations

import os
import subprocess
import sys
from datetime import datetime

import pytest

from doge.sansad import FetchFailed, Response, SourceClient
from tests.conftest import at


class SlowTransport:
    """Answers each request after the next of its delays, on a clock of its own that only
    its answers and the client's waits move, and notes when each request came."""

    def __init__(self, delays: list[float], status: int = 200) -> None:
        self.delays = iter(delays)
        self.status = status
        self.now = 100.0
        self.starts: list[float] = []

    def get(self, url: str) -> Response:
        self.starts.append(self.now)
        self.now += next(self.delays)
        if self.status != 200:
            raise FetchFailed(url, "no answer")
        return Response(url, 200, b"\xff\xd8\xff")

    def save(self, response: Response, fetched_at: datetime) -> None:
        pass

    def sleep(self, seconds: float) -> None:
        self.now += seconds


@pytest.mark.parametrize("status", [200, 503])
def test_the_wait_counts_the_time_an_answer_took_unless_it_took_the_whole_interval(status: int) -> None:
    # The 2.5 s answer could be a transport's retry, asked again just before it came.
    transport = SlowTransport([0.5, 1.0, 2.5, 0.5], status)
    client = SourceClient(
        transport, transport, at("2026-12-18 10:17"), sleep=transport.sleep, monotonic=lambda: transport.now
    )

    for _ in range(4):
        try:
            client.photo("https://sansad.in/photo")
        except FetchFailed:
            assert status != 200

    assert transport.starts == [100.0, 102.0, 104.0, 108.5]


def test_time_spent_between_requests_counts_towards_the_wait() -> None:
    transport = SlowTransport([0.5, 0.5, 0.5])
    client = SourceClient(
        transport, transport, at("2026-12-18 10:17"), sleep=transport.sleep, monotonic=lambda: transport.now
    )

    client.photo("https://sansad.in/photo")
    transport.now += 0.5
    client.photo("https://sansad.in/photo")
    transport.now += 10
    client.photo("https://sansad.in/photo")

    assert transport.starts == [100.0, 102.0, 112.5]


def test_the_api_and_the_loader_start_without_the_pdf_reader() -> None:
    script = "import sys, doge.main, doge.loader; sys.exit('pypdf' in sys.modules)"
    env = os.environ | {"DATABASE_URL": "postgresql+psycopg://nobody@localhost/none"}  # never connected to
    assert subprocess.run([sys.executable, "-c", script], env=env).returncode == 0
