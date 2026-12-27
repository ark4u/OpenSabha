"""The real transport against a local HTTP/1.1 server: compression, one kept connection, bounded retries."""

from __future__ import annotations

import gzip
import json
import threading
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from lag_logger import FetchError, HttpTransport

BODY = json.dumps([{"quesNo": n, "subjects": "प्रश्न"} for n in range(500)]).encode()

Reply = Callable[["Handler"], None]


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server: LocalServer

    def setup(self) -> None:
        super().setup()
        self.server.connections += 1

    def do_GET(self) -> None:
        self.server.requests.append((self.path, dict(self.headers)))
        replies = self.server.replies
        # The last reply repeats.
        (replies.pop(0) if len(replies) > 1 else replies[0])(self)

    def log_message(self, format: str, *args: object) -> None:
        pass


class LocalServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), Handler)
        self.connections = 0
        self.requests: list[tuple[str, dict[str, str]]] = []
        self.replies: list[Reply] = [answer(BODY)]
        self.url = f"http://127.0.0.1:{self.server_port}/api"


def answer(body: bytes = b"", status: int = 200, **headers: str) -> Reply:
    def reply(handler: Handler) -> None:
        handler.send_response(status)
        handler.send_header("Content-Length", str(len(body)))
        for name, value in headers.items():
            handler.send_header(name.replace("_", "-"), value)
        handler.end_headers()
        handler.wfile.write(body)

    return reply


def answer_then_hang_up(handler: Handler) -> None:
    """Answer as if keeping the connection open, then close it, as an idle timeout does."""
    answer(BODY)(handler)
    handler.close_connection = True


def hang_up(handler: Handler) -> None:
    handler.close_connection = True


def cut_off(handler: Handler) -> None:
    handler.send_response(200)
    handler.send_header("Content-Length", str(len(BODY)))
    handler.end_headers()
    handler.wfile.write(BODY[:100])
    handler.close_connection = True


def cut_off_chunked(handler: Handler) -> None:
    handler.send_response(200)
    handler.send_header("Transfer-Encoding", "chunked")
    handler.end_headers()
    handler.wfile.write(b"100\r\n[1, 2")
    handler.close_connection = True


@pytest.fixture
def server() -> Iterator[LocalServer]:
    local = LocalServer()
    threading.Thread(target=local.serve_forever, args=(0.01,), daemon=True).start()
    yield local
    local.shutdown()
    local.server_close()


@pytest.fixture
def waits() -> list[float]:
    return []


@pytest.fixture
def transport(waits: list[float]) -> Iterator[HttpTransport]:
    http = HttpTransport(timeout_seconds=5, sleep=waits.append)
    yield http
    http.close()


def test_it_asks_for_gzip_and_decodes_it(server: LocalServer, transport: HttpTransport) -> None:
    server.replies = [answer(gzip.compress(BODY), Content_Encoding="gzip")]

    assert transport.get(server.url) == BODY
    [(_, headers)] = server.requests
    assert headers["Accept-Encoding"] == "gzip"


def test_an_uncompressed_answer_is_returned_as_it_is(server: LocalServer, transport: HttpTransport) -> None:
    assert transport.get(server.url) == BODY


def test_a_corrupt_gzip_answer_is_a_fetch_error(server: LocalServer, transport: HttpTransport) -> None:
    whole = gzip.compress(BODY)
    garbled = whole[:40] + b"\0" * 40 + whole[80:]
    server.replies = [answer(body, Content_Encoding="gzip") for body in (BODY, whole[:-20], garbled)]

    for _ in range(3):
        with pytest.raises(FetchError, match="unreadable gzip answer"):
            transport.get(server.url)


def test_requests_in_a_row_share_one_connection(server: LocalServer, transport: HttpTransport) -> None:
    for n in range(10):
        assert transport.get(f"{server.url}?page={n}") == BODY

    assert server.connections == 1
    assert [path for path, _ in server.requests] == [f"/api?page={n}" for n in range(10)]


def test_a_connection_closed_while_idle_is_replaced_without_a_wait(
    server: LocalServer, transport: HttpTransport, waits: list[float]
) -> None:
    server.replies = [answer_then_hang_up]

    assert [transport.get(server.url) for _ in range(5)] == [BODY] * 5
    assert server.connections == 5
    assert waits == []


@pytest.mark.parametrize(
    "failure", [*(answer(status=s) for s in (429, 502, 503, 504)), hang_up, cut_off, cut_off_chunked]
)
def test_a_passing_failure_is_asked_again(
    server: LocalServer, transport: HttpTransport, waits: list[float], failure: Reply
) -> None:
    server.replies = [failure, failure, answer(BODY)]

    assert transport.get(server.url) == BODY
    assert waits == [2.0, 4.0]


def test_a_timeout_is_asked_again(server: LocalServer, waits: list[float]) -> None:
    release = threading.Event()

    def stall(handler: Handler) -> None:
        release.wait(10)
        handler.close_connection = True

    server.replies = [stall, answer(BODY)]
    transport = HttpTransport(timeout_seconds=0.3, sleep=waits.append)
    try:
        assert transport.get(server.url) == BODY
    finally:
        release.set()
        transport.close()
    assert waits == [2.0]


@pytest.mark.parametrize("status", [400, 401, 403, 404, 500])
def test_a_refusal_is_not_asked_again(
    server: LocalServer, transport: HttpTransport, waits: list[float], status: int
) -> None:
    server.replies = [answer(status=status)]

    with pytest.raises(FetchError, match=f"HTTP {status}"):
        transport.get(server.url)
    assert len(server.requests) == 1
    assert waits == []


def test_retries_run_out_for_one_request_and_then_for_the_whole_run(
    server: LocalServer, transport: HttpTransport, waits: list[float]
) -> None:
    server.replies = [answer(status=503)]
    asked = []
    for _ in range(4):
        before = len(server.requests)
        with pytest.raises(FetchError, match="HTTP 503"):
            transport.get(server.url)
        asked.append(len(server.requests) - before)

    assert asked == [3, 3, 1, 1]
    assert waits == [2.0, 4.0, 2.0, 4.0]


@pytest.mark.parametrize(
    ("retry_after", "expected"),
    [("1", [2.0]), ("7", [7.0]), ("120", []), ("Sun, 27 Dec 2026 10:00:00 GMT", [])],
)
def test_it_waits_as_long_as_retry_after_asks_or_gives_up(
    server: LocalServer, transport: HttpTransport, waits: list[float], retry_after: str, expected: list[float]
) -> None:
    server.replies = [answer(status=503, Retry_After=retry_after), answer(BODY)]

    if expected:
        assert transport.get(server.url) == BODY
    else:
        with pytest.raises(FetchError, match="HTTP 503"):
            transport.get(server.url)
    assert waits == expected


def test_a_gzip_bomb_and_an_oversized_answer_are_rejected_and_the_next_request_works(
    server: LocalServer, waits: list[float]
) -> None:
    bomb = gzip.compress(b"0" * 50_000_000)
    assert len(bomb) < 100_000
    server.replies = [answer(bomb, Content_Encoding="gzip"), answer(b"0" * 100_001), answer(b"0" * 100_000)]
    transport = HttpTransport(timeout_seconds=5, sleep=waits.append, max_body_bytes=100_000)

    with pytest.raises(FetchError, match="decompressed answer larger than 100000 bytes"):
        transport.get(server.url)
    with pytest.raises(FetchError, match="^answer larger than 100000 bytes"):
        transport.get(server.url)
    assert len(transport.get(server.url)) == 100_000
    assert waits == []
    transport.close()


def test_a_redirect_is_followed_but_not_forever(server: LocalServer, transport: HttpTransport) -> None:
    server.replies = [answer(status=302, Location="/moved?to=here"), answer(BODY), answer(status=302, Location="/loop")]

    assert transport.get(server.url) == BODY
    assert server.requests[-1][0] == "/moved?to=here"
    with pytest.raises(FetchError, match="too many redirects"):
        transport.get(server.url)
