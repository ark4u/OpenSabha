"""Tests for the per-app House-wide aggregate cache and state/constituency list queries."""

from __future__ import annotations

import concurrent.futures
import datetime as dt

from fastapi.testclient import TestClient
from sqlalchemy import Engine, delete, insert, select, update

from doge.api import create_app
from doge.db import attendance, constituency, member, office, party, party_snapshot, person, question, record_source, sitting
from doge.offices import MinisterLevel, OfficeKind
from doge.sansad import AttendanceCode

from tests.conftest import FETCHED, Site, at, recorded

DHARMAPURI = "/members/5814-dharmapuri-tamil-nadu"
WAYANAD = "/constituencies/wayanad-keralam"


def test_empty_database_does_not_fail(engine: Engine) -> None:
    client = TestClient(create_app(engine, FETCHED))
    assert client.get("/states").json() == {"states": [], "sources": None}
    assert client.get(DHARMAPURI).status_code == 404
    assert client.get(WAYANAD).status_code == 404


def test_cache_invalidates_when_attendance_or_office_or_sitting_or_questions_change(engine: Engine) -> None:
    recorded(engine, questions=True)
    app = create_app(engine, FETCHED)
    client = TestClient(app)

    before_member = client.get(DHARMAPURI).json()
    before_const = client.get(WAYANAD).json()
    # Warm hit returns identical payload.
    assert client.get(DHARMAPURI).json() == before_member
    assert client.get(WAYANAD).json() == before_const

    # 1. Updating attendance + its record_source timestamp invalidates immediately.
    later = FETCHED.now() + dt.timedelta(days=1)
    with engine.begin() as connection:
        member_id = connection.execute(
            select(member.c.id).where(member.c.mpsno == 5814, member.c.lok_sabha == 18)
        ).scalar_one()
        one_day = connection.execute(
            select(attendance.c.date)
            .where(attendance.c.member_id == member_id, attendance.c.code == AttendanceCode.NOT_SIGNED.value)
            .limit(1)
        ).scalar_one()
        connection.execute(
            update(attendance)
            .where(attendance.c.member_id == member_id, attendance.c.date == one_day)
            .values(code=AttendanceCode.SIGNED.value)
        )
        connection.execute(
            update(record_source)
            .where(record_source.c.record_type == f"attendance/{one_day.isoformat()}")
            .values(fetched_at=later)
        )

    after_att = client.get(DHARMAPURI).json()
    assert after_att["attendance"]["signed"] == before_member["attendance"]["signed"] + 1
    assert after_att["attendance"]["house_average"]["share"] > before_member["attendance"]["house_average"]["share"]

    # 2. Adding a Minister office invalidates questions snapshot (measured sittings drop).
    with engine.begin() as connection:
        person_id = connection.execute(select(person.c.id).where(person.c.mpsno == 5814)).scalar_one()
        day = connection.execute(
            select(sitting.c.date)
            .where(
                sitting.c.lok_sabha == 18,
                sitting.c.date.in_(select(question.c.answer_date).where(question.c.lok_sabha == 18)),
            )
            .order_by(sitting.c.date.desc())
            .limit(1)
        ).scalar_one()
        connection.execute(
            insert(office).values(
                person_id=person_id,
                kind=OfficeKind.MINISTER.value,
                level=MinisterLevel.MINISTER_OF_STATE.value,
                first_date=day,
                last_date=day,
                source_url="https://sansad.in/ls/members/biography/5814?from=members",
                fetched_at=later,
            )
        )

    after_office = client.get(DHARMAPURI).json()
    assert after_office["questions"]["sittings"] == before_member["questions"]["sittings"] - 1

    # 3. Updating a questions record_source timestamp refreshes questions source fetched_at.
    q_later = later + dt.timedelta(days=1)
    with engine.begin() as connection:
        connection.execute(
            update(record_source)
            .where(record_source.c.record_type.startswith("questions/"))
            .values(fetched_at=q_later)
        )

    after_q = client.get(DHARMAPURI).json()
    assert after_q["questions"]["source"]["fetched_at"] != before_member["questions"]["source"]["fetched_at"]

    # 4. Removing a sitting invalidates questions snapshot.
    with engine.begin() as connection:
        connection.execute(delete(sitting).where(sitting.c.lok_sabha == 18, sitting.c.date == day))

    after_sit = client.get(DHARMAPURI).json()
    assert after_sit["questions"]["sittings"] <= after_office["questions"]["sittings"]


def test_concurrent_cold_requests_all_succeed_with_identical_output(engine: Engine) -> None:
    recorded(engine, questions=True)
    app = create_app(engine, FETCHED)
    client = TestClient(app)

    def fetch(_: int) -> tuple[int, str]:
        response = client.get(DHARMAPURI)
        return response.status_code, response.text

    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as pool:
        results = list(pool.map(fetch, range(20)))

    assert all(status == 200 for status, _ in results)
    assert len({body for _, body in results}) == 1


def test_states_and_constituencies_ignore_other_lok_sabha_rows(engine: Engine) -> None:
    site = Site(engine)
    recorded(engine)
    before_states = site.get("/states", FETCHED)
    before_search = site.get("/search?q=Mani", FETCHED)

    with engine.begin() as connection:
        mani_mpsno = 5814
        const_id = connection.execute(
            select(constituency.c.id).where(constituency.c.name == "Dharmapuri", constituency.c.state == "Tamil Nadu")
        ).scalar_one()
        other_party = connection.execute(select(party.c.id).order_by(party.c.id).limit(1)).scalar_one()
        ls17_member_id = connection.execute(
            insert(member)
            .values(
                lok_sabha=17,
                mpsno=mani_mpsno,
                constituency_id=const_id,
                slug="5814-dharmapuri-tamil-nadu-ls17",
                sitting=True,
                listed_at=at("2020-01-01 10:00").now(),
            )
            .returning(member.c.id)
        ).scalar_one()
        connection.execute(
            insert(party_snapshot).values(
                member_id=ls17_member_id,
                date=dt.date(2030, 1, 1),
                party_id=other_party,
            )
        )

    assert site.get("/states", FETCHED) == before_states
    assert site.get("/search?q=Mani", FETCHED) == before_search
