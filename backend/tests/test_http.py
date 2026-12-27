"""How the read API sends its answers: JSON gzipped for a client that takes it, and photos
as they are, with an ETag to ask again by."""

from __future__ import annotations

import gzip
from collections.abc import Iterator

import httpx2
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, update

from doge.api import create_app
from doge.db import photo
from doge.loader import load_bills, load_members, load_photos, optimize_photo
from tests.conftest import FETCHED, MEMBERS, PHOTO, VACANT, Site, empty_database, only, saved, saved_bills

PHOTO_PATH = "/people/5814/photo"


@pytest.fixture(scope="module")
def loaded_engine(database_url: str) -> Iterator[Engine]:
    engine = empty_database(database_url)
    site = Site(engine, only(saved(MEMBERS), 5814), saved(VACANT), saved(PHOTO), *saved_bills())
    load_members(engine, site.client(FETCHED))
    load_photos(engine, site.client(FETCHED))
    load_bills(engine, site.client(FETCHED))
    yield engine
    engine.dispose()


@pytest.fixture
def client(loaded_engine: Engine) -> TestClient:
    return TestClient(create_app(loaded_engine, FETCHED))


def fetch(client: TestClient, path: str, accept_encoding: str) -> tuple[httpx2.Response, bytes]:
    """An answer, and its body as sent, before the client decompresses it."""
    with client.stream("GET", path, headers={"Accept-Encoding": accept_encoding}) as response:
        return response, b"".join(response.iter_raw())


def test_large_json_is_gzipped_for_a_client_that_takes_it(client: TestClient) -> None:
    plain, plain_body = fetch(client, "/bills", "identity")
    zipped, zipped_body = fetch(client, "/bills", "gzip, deflate, br")

    assert "content-encoding" not in plain.headers
    assert zipped.headers["content-encoding"] == "gzip"
    assert gzip.decompress(zipped_body) == plain_body
    assert int(zipped.headers["content-length"]) == len(zipped_body) < len(plain_body) / 4
    # A cache between them must keep the two apart.
    assert plain.headers["vary"] == zipped.headers["vary"] == "Accept-Encoding"


def test_small_json_is_not_gzipped(client: TestClient) -> None:
    response, body = fetch(client, "/health", "gzip")

    assert "content-encoding" not in response.headers
    assert body == b'{"status":"ok"}'


@pytest.mark.parametrize("media_type", ["image/jpeg", "image/png", "image/webp"])
def test_a_photo_is_never_gzipped(client: TestClient, loaded_engine: Engine, media_type: str) -> None:
    # Bytes gzip would shrink, and enough of them, so only their type keeps them as they are.
    content = b"\xff\xd8\xff" + b"photo" * 1000
    with loaded_engine.connect() as connection:
        before = connection.execute(photo.select()).one()
    try:
        with loaded_engine.begin() as connection:
            connection.execute(update(photo).values(media_type=media_type, content=content))
        response, body = fetch(client, PHOTO_PATH, "gzip")
    finally:
        with loaded_engine.begin() as connection:
            connection.execute(update(photo).values(media_type=before.media_type, content=before.content))

    assert response.headers["content-type"] == media_type
    assert "content-encoding" not in response.headers
    assert body == content
    assert response.headers["content-length"] == str(len(content))


def test_a_photo_is_kept_for_a_day_and_not_sent_again_unchanged(client: TestClient) -> None:
    first = client.get(PHOTO_PATH)
    etag = first.headers["etag"]
    assert first.headers["cache-control"] == "public, max-age=86400"
    assert etag.startswith('"') and etag.endswith('"')

    for named in (etag, f"W/{etag}", f'"other", {etag}', f'"a,b",W/{etag} , "c"', "*", " * "):
        again = client.get(PHOTO_PATH, headers={"If-None-Match": named})
        assert (again.status_code, again.content) == (304, b""), named
        assert again.headers["etag"] == etag
        assert again.headers["cache-control"] == "public, max-age=86400"
    two_headers = client.get(PHOTO_PATH, headers=[("If-None-Match", '"other"'), ("If-None-Match", etag)])
    assert two_headers.status_code == 304


def _stored_photo() -> bytes:
    raw = saved(PHOTO).content
    assert raw is not None
    content, _ = optimize_photo(raw, "image/jpeg")
    return content


def test_a_photo_is_sent_when_the_client_has_another_or_the_header_is_malformed(client: TestClient) -> None:
    etag = client.get(PHOTO_PATH).headers["etag"]
    expected = _stored_photo()
    for named in ('"other"', '"*"', "", ",", '"', etag.strip('"'), f'"x{etag[1:]}', etag[:-1]):
        response = client.get(PHOTO_PATH, headers={"If-None-Match": named})
        assert response.status_code == 200, named
        assert response.content == expected


def test_a_replaced_photo_has_another_etag(client: TestClient, loaded_engine: Engine) -> None:
    etag = client.get(PHOTO_PATH).headers["etag"]
    content = _stored_photo()
    try:
        with loaded_engine.begin() as connection:
            # The same length, so only the bytes tell them apart.
            connection.execute(update(photo).values(content=content[:-1] + bytes([content[-1] ^ 1])))
        response = client.get(PHOTO_PATH, headers={"If-None-Match": etag})
    finally:
        with loaded_engine.begin() as connection:
            connection.execute(update(photo).values(content=content))
    assert response.status_code == 200
    assert response.headers["etag"] != etag


def test_a_missing_photo_is_404_whatever_the_client_has(client: TestClient) -> None:
    response = client.get("/people/4022/photo", headers={"If-None-Match": "*"})
    assert response.status_code == 404
    assert "etag" not in response.headers
