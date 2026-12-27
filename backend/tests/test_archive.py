"""The raw archive: which answers are saved, and which only repeat the last one (ADR 0003)."""

from __future__ import annotations

from sqlalchemy import Engine, select

from doge.archive import RawArchive
from doge.clock import IST
from doge.db import photo, raw_response, record_source
from doge.loader import load_members, load_photos
from doge.sansad import Response
from tests.conftest import MEMBERS, PHOTO, VACANT, Site, at, only, saved

URL = "https://sansad.in/example"
ANSWER = b'{"answer": 1}'
# Large, and not to be compressed: Postgres keeps such a body apart from its row.
IMAGE = b"\xff\xd8\xff" + bytes(i * i % 251 for i in range(50_000))


def rows(engine: Engine) -> list[tuple[str, str, int, bytes]]:
    """Every saved answer in order: its URL, IST day and time, status and body."""
    with engine.connect() as connection:
        found = connection.execute(select(raw_response).order_by(raw_response.c.id)).all()
    return [(r.url, r.fetched_at.astimezone(IST).strftime("%d %H:%M"), r.status, r.body) for r in found]


def test_an_answer_that_repeats_the_last_one_is_not_saved_again(engine: Engine) -> None:
    archive = RawArchive(engine)
    for body in (ANSWER, IMAGE, b""):
        archive.save(Response(URL, 200, body), at("2026-12-18 09:00").now())
        archive.save(Response(URL, 200, body), at("2026-12-18 09:15").now())
        # Another run, another archive: what it repeats is in the database.
        RawArchive(engine).save(Response(URL, 200, body), at("2026-12-19 09:00").now())

    assert rows(engine) == [(URL, "18 09:00", 200, body) for body in (ANSWER, IMAGE, b"")]


def test_every_change_is_saved_even_back_to_an_earlier_answer(engine: Engine) -> None:
    archive = RawArchive(engine)
    changed = IMAGE[:-1] + b"\x00"  # the same length, one byte apart
    answers = [(200, IMAGE), (200, changed), (200, IMAGE), (503, IMAGE), (200, IMAGE), (200, b"")]
    for minute, (status, body) in enumerate(answers):
        archive.save(Response(URL, status, body), at(f"2026-12-18 09:0{minute}").now())

    assert rows(engine) == [(URL, f"18 09:0{i}", status, body) for i, (status, body) in enumerate(answers)]


def test_the_same_answer_from_another_address_is_saved(engine: Engine) -> None:
    archive = RawArchive(engine)
    for url in (URL, URL + "?page=2", URL):
        archive.save(Response(url, 200, ANSWER), at("2026-12-18 09:00").now())

    assert [url for url, *_ in rows(engine)] == [URL, URL + "?page=2"]


def test_loading_unchanged_answers_again_saves_none_but_still_dates_the_records(engine: Engine) -> None:
    site = Site(engine, only(saved(MEMBERS), 5814), saved(VACANT), saved(PHOTO))
    first, again = at("2026-12-18 10:17"), at("2027-01-20 10:17")
    load_members(engine, site.client(first))
    load_photos(engine, site.client(first))
    before = rows(engine)

    load_members(engine, site.client(again))
    assert load_photos(engine, site.client(again)) == 1

    assert len(before) == 3 and rows(engine) == before
    with engine.connect() as connection:
        assert set(connection.execute(select(record_source.c.fetched_at)).scalars()) == {again.now()}
        assert connection.execute(select(photo.c.fetched_at)).scalar_one() == again.now()
