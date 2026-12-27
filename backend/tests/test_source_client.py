"""The sansad.in client asks gently and archives every answer: as it came or, for
Member answers, cut down to the fields DOGE keeps. Its real transport asks again after
passing trouble, and gives up on an answer that is too slow or too big. What it needs only
for asking or for reading a PDF is not loaded before then."""

from __future__ import annotations

import json
import os
import socket
import struct
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime

import pytest

from doge.sansad import FetchFailed, HttpTransport, ReplayTransport, Response, ShapeChanged, SourceClient
from tests.conftest import at, saved


class Recorder:
    """Stands in for the transport and the archive, noting the order things happen in."""

    def __init__(self, replay: ReplayTransport) -> None:
        self.replay = replay
        self.events: list[str] = []
        self.archived: list[tuple[Response, datetime]] = []

    def get(self, url: str) -> Response:
        self.events.append("request")
        return self.replay.get(url)

    def save(self, response: Response, fetched_at: datetime) -> None:
        self.events.append(f"archive {response.status}")
        self.archived.append((response, fetched_at))


def test_requests_go_one_at_a_time_with_a_wait_between_and_every_answer_is_archived() -> None:
    members = saved("members-2026-12-18.json")
    vacant = saved("vacant-constituencies-2026-12-18.json")
    photo = saved("photo-5814-stand-in.json")
    recorder = Recorder(ReplayTransport([members, vacant, photo]))
    client = SourceClient(
        recorder,
        recorder,
        at("2026-12-18 10:17"),
        sleep=lambda seconds: recorder.events.append(f"wait {seconds}s"),
        monotonic=lambda: 0.0,
    )

    client.members()
    client.vacant_constituencies()
    client.photo(photo.url)
    with pytest.raises(FetchFailed, match="HTTP 404"):
        client.photo("https://sansad.in/getFile/dms/fetch/missing")

    assert recorder.events == [
        "request", "archive 200",
        "wait 2.0s", "request", "archive 200",
        "wait 2.0s", "request", "archive 200",
        "wait 2.0s", "request", "archive 404",
    ]  # fmt: skip
    assert [(response.url, fetched_at.isoformat()) for response, fetched_at in recorder.archived] == [
        ("https://sansad.in/api_ls/member?loksabha=18&size=600&page=1&locale=en", "2026-12-18T10:17:00+05:30"),
        ("https://sansad.in/api_ls/member/vacantConstituency?loksabha=18&locale=en", "2026-12-18T10:17:00+05:30"),
        (photo.url, "2026-12-18T10:17:00+05:30"),
        ("https://sansad.in/getFile/dms/fetch/missing", "2026-12-18T10:17:00+05:30"),
    ]
    bodies = [response.body for response, _ in recorder.archived]
    assert json.loads(bodies[0]) == members.body  # the saved list holds only the kept fields already
    assert json.loads(bodies[1]) == vacant.body
    assert bodies[2] == photo.content


def test_a_photo_is_only_fetched_from_sansad_in() -> None:
    recorder = Recorder(ReplayTransport([]))
    client = SourceClient(recorder, recorder, at("2026-12-18 10:17"), sleep=lambda seconds: None)

    with pytest.raises(ShapeChanged, match="not on sansad.in"):
        client.photo("https://example.com/photo.jpg")
    assert recorder.events == []


type Reply = Callable[[socket.socket], None]


class LocalServer:
    """A web server on this machine that answers each request with the next of its
    replies, the last one over and over, and notes the requests and connections it gets."""

    def __init__(self) -> None:
        self.replies: list[Reply] = []
        self.requests = 0
        self.connections = 0
        self.listener = socket.create_server(("127.0.0.1", 0))
        self.url = f"http://127.0.0.1:{self.listener.getsockname()[1]}/"
        threading.Thread(target=self._listen, daemon=True).start()

    def _listen(self) -> None:
        while True:
            try:
                connection, _ = self.listener.accept()
            except OSError:
                return  # closed: the test is over
            self.connections += 1
            threading.Thread(target=self._serve, args=(connection,), daemon=True).start()

    def _serve(self, connection: socket.socket) -> None:
        with connection:
            try:
                while connection.fileno() != -1 and connection.recv(65536):
                    reply = self.replies[min(self.requests, len(self.replies) - 1)]
                    self.requests += 1
                    reply(connection)
            except OSError:
                pass  # the client hung up


def answer(status: int, body: bytes = b"[]", headers: str = "") -> Reply:
    head = f"HTTP/1.1 {status} X\r\nContent-Length: {len(body)}\r\n{headers}\r\n".encode()
    return lambda connection: connection.sendall(head + body)


def reset(connection: socket.socket) -> None:
    """Drops the connection with a TCP RST, answering nothing."""
    connection.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
    connection.close()


def cut_off(connection: socket.socket) -> None:
    """Closes the connection partway through a body."""
    connection.sendall(b"HTTP/1.1 200 X\r\nContent-Length: 100\r\n\r\n[")
    connection.close()


def say_nothing(connection: socket.socket) -> None:
    """Leaves the request unanswered until the client hangs up."""
    connection.recv(1)
    connection.close()


def drip(connection: socket.socket) -> None:
    """20 KB, 1 KB every quarter of a second: 4.75 s in all."""
    connection.sendall(b"HTTP/1.1 200 X\r\nContent-Length: 20480\r\n\r\n")
    for piece in range(20):
        time.sleep(0.25 if piece else 0)
        connection.sendall(b"x" * 1024)


@pytest.fixture
def server() -> Iterator[LocalServer]:
    local = LocalServer()
    yield local
    local.listener.close()


@pytest.mark.parametrize("trouble", [answer(429), answer(502), answer(503), answer(504), reset, cut_off, say_nothing])
def test_passing_trouble_is_asked_about_again(server: LocalServer, trouble: Reply) -> None:
    server.replies = [trouble, answer(200, b"[1]")]
    waits: list[float] = []

    response = HttpTransport(timeout_seconds=0.3, sleep=waits.append).get(server.url)

    assert response == Response(server.url, 200, b"[1]")
    assert server.requests == 2
    assert len(waits) == 1 and 2 <= waits[0] <= 3


def test_lasting_trouble_is_reported_after_two_retries_each_waiting_longer(server: LocalServer) -> None:
    server.replies = [answer(503, b"down")]
    waits: list[float] = []
    transport = HttpTransport(sleep=waits.append)

    assert transport.get(server.url) == Response(server.url, 503, b"down")
    assert server.requests == 3
    assert len(waits) == 2 and 2 <= waits[0] <= 3 and 4 <= waits[1] <= 5

    server.replies = [reset]
    with pytest.raises(FetchFailed, match="no answer"):
        transport.get(server.url)
    assert server.requests == 6


def test_a_server_that_cannot_be_reached_is_tried_three_times() -> None:
    with socket.create_server(("127.0.0.1", 0)) as listener:
        port = listener.getsockname()[1]
    waits: list[float] = []

    with pytest.raises(FetchFailed, match="ConnectError"):
        HttpTransport(sleep=waits.append).get(f"http://127.0.0.1:{port}/")
    assert len(waits) == 2


@pytest.mark.parametrize("status", [302, 400, 401, 403, 404, 410, 500])
def test_any_other_answer_is_taken_as_it_is(server: LocalServer, status: int) -> None:
    server.replies = [answer(status, b"no", "Location: /elsewhere\r\n" if status == 302 else "")]
    waits: list[float] = []

    assert HttpTransport(sleep=waits.append).get(server.url) == Response(server.url, status, b"no")
    assert server.requests == 1
    assert waits == []


@pytest.mark.parametrize(
    ("retry_after", "shortest", "longest"),
    [
        ("7", 7, 7),
        ("3600", 30, 30),
        ("0", 2, 3),
        ("soon", 2, 3),
        (timedelta(seconds=20), 10, 20),
        (timedelta(hours=1), 30, 30),
        (timedelta(hours=-1), 2, 3),
    ],
    ids=["seconds", "too long", "none", "unreadable", "date", "far date", "past date"],
)
def test_the_wait_sansad_in_asks_for_is_kept_up_to_30_seconds(
    server: LocalServer, retry_after: str | timedelta, shortest: float, longest: float
) -> None:
    """A timedelta is sent as the date that far from now."""
    if isinstance(retry_after, timedelta):
        retry_after = format_datetime(datetime.now(UTC) + retry_after, usegmt=True)
    server.replies = [answer(429, headers=f"Retry-After: {retry_after}\r\n"), answer(200)]
    waits: list[float] = []

    assert HttpTransport(sleep=waits.append).get(server.url).status == 200
    assert len(waits) == 1 and shortest <= waits[0] <= longest


def test_no_retry_is_started_that_the_deadline_leaves_no_time_for(server: LocalServer) -> None:
    server.replies = [answer(503, headers="Retry-After: 20\r\n"), answer(200)]
    waits: list[float] = []

    assert HttpTransport(deadline_seconds=10, sleep=waits.append).get(server.url).status == 503
    assert server.requests == 1
    assert waits == []


def test_an_answer_that_drips_in_is_given_up_on_at_the_deadline(server: LocalServer) -> None:
    server.replies = [drip]
    started = time.monotonic()

    with pytest.raises(FetchFailed, match="not complete after 1 s"):
        HttpTransport(timeout_seconds=1, deadline_seconds=1).get(server.url)
    assert 1 <= time.monotonic() - started < 3
    assert server.requests == 1


@pytest.mark.parametrize("says_its_length", [True, False])
def test_an_answer_that_is_too_big_is_given_up_on_before_it_is_read_whole(
    server: LocalServer, says_its_length: bool
) -> None:
    sent = 0
    stopped = threading.Event()

    def flood(connection: socket.socket) -> None:
        """Offers 64 MB, a megabyte at a time."""
        nonlocal sent
        length = f"Content-Length: {64 * 1024 * 1024}\r\n" if says_its_length else ""
        try:
            connection.sendall(f"HTTP/1.1 200 X\r\n{length}\r\n".encode())
            for _ in range(64):
                connection.sendall(b"x" * 1024 * 1024)
                sent += 1
        finally:
            stopped.set()

    server.replies = [flood]
    with pytest.raises(FetchFailed, match="over 100000 bytes"):
        HttpTransport(max_bytes=100_000).get(server.url)
    assert stopped.wait(5)
    assert sent < 32  # what the socket buffers took, not the whole answer
    assert server.requests == 1


def test_an_answer_of_exactly_the_most_bytes_is_kept(server: LocalServer) -> None:
    server.replies = [answer(200, b"x" * 1000)]

    assert HttpTransport(max_bytes=1000).get(server.url).body == b"x" * 1000


def test_a_connection_is_kept_through_a_pause_of_up_to_30_seconds(
    server: LocalServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    server.replies = [answer(200)]
    transport = HttpTransport()
    real = time.monotonic
    transport.get(server.url)

    monkeypatch.setattr(time, "monotonic", lambda: real() + 25)
    transport.get(server.url)
    assert (server.requests, server.connections) == (2, 1)

    monkeypatch.setattr(time, "monotonic", lambda: real() + 60)
    transport.get(server.url)
    assert (server.requests, server.connections) == (3, 2)


@pytest.mark.parametrize("module", ["doge.main", "doge.loader"])
def test_the_api_and_the_loader_start_without_the_http_client_or_the_pdf_reader(module: str) -> None:
    script = f"import sys, {module}; print(sorted({{'httpx2', 'pypdf'}} & sys.modules.keys()))"
    # Never connected to: the API does not look for migrations to run.
    env = os.environ | {"DATABASE_URL": "postgresql+psycopg://nobody@localhost/none", "DOGE_MIGRATE_ON_START": "0"}
    run = subprocess.run([sys.executable, "-c", script], env=env, capture_output=True, text=True)
    assert (run.returncode, run.stdout.strip()) == (0, "[]"), run.stderr
