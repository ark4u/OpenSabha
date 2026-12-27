"""Offices: Ministers with their levels and Ministries, the Speaker, the Deputy Speaker
and the Leader of the Opposition, loaded from sansad.in's answers of 18 Dec 2026 and
read on the Member, Person and Ministry pages."""

from __future__ import annotations

import json
import logging
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, delete, func, select

from doge import loader
from doge.api import create_app
from doge.clock import FixedClock
from doge.db import POSITIONS_HELD_SOURCES, member, ministry, office, office_ministry, party_snapshot, person, raw_response, record_source
from doge.loader import load_members, load_offices, load_photos
from doge.offices import OfficeKind
from doge.record import held_offices, measure_over
from doge.sansad import SavedResponse, ShapeChanged
from tests.conftest import (
    COUNCIL,
    FETCHED,
    FIXTURES,
    MEMBERS,
    MEMBERS_AND_OFFICES,
    OFFICE_PAGES,
    PHOTO,
    POSITIONS,
    VACANT,
    Site,
    at,
    entry,
    load_members_and_offices,
    only,
    saved,
    saved_offices,
    start_from,
)

LUCKNOW = "/members/4268-lucknow-uttar-pradesh"  # Rajnath Singh
KOTA = "/members/4716-kota-rajasthan"  # Om Birla
SAMBALPUR = "/members/3999-sambalpur-odisha"  # Dharmendra Pradhan
SITHARAMAN = "/people/rs-2288-nirmala-sitharaman"
RS_PHOTO = "photo-rs-2288-stand-in.json"

LS = "Lok Sabha Secretariat"


def source(url: str, clock: FixedClock = FETCHED, credit: str = LS) -> dict[str, str]:
    return {"credit": credit, "url": url, "fetched_at": clock.now().isoformat()}


def history_page(mpsno: int) -> str:
    return f"https://sansad.in/ls/members/biography/{mpsno}?from=members"


def with_offices(engine: Engine, read_log: bool = False) -> Site:
    """The saved Member list, then the saved Offices, both loaded at FETCHED; loaded by this
    test itself with `read_log`, because a copied database logs nothing."""
    site = Site(engine, saved(MEMBERS), saved(VACANT), *saved_offices())
    if read_log:
        load_members_and_offices(engine, site)
    else:
        start_from(engine, MEMBERS_AND_OFFICES, lambda: load_members_and_offices(engine, site))
    return site


def answer(site: Site, url_end: str) -> SavedResponse:
    """The saved answer the site gives for a URL, to edit in a test."""
    return next(r for r in site.transport.saved if r.url.endswith(url_end))


def council_entry(site: Site, mpsno: int) -> dict[str, Any]:
    entries: list[dict[str, Any]] = answer(site, "getInCouncilOfMinisters").body
    return next(e for e in entries if e["mpsno"] == mpsno)


def minister(level: str, ministries: dict[str, str], first: str, url: str, last: str | None = None) -> dict[str, Any]:
    return {
        "kind": "minister",
        "level": level,
        "ministries": [{"slug": slug, "name": name} for slug, name in ministries.items()],
        "first_date": first,
        "last_date": last,
        "end_not_published": False,
        "source": source(url),
    }


def test_a_member_page_gives_the_ministerial_offices_with_level_ministries_and_dates(engine: Engine) -> None:
    site = with_offices(engine)

    page = site.get(LUCKNOW, FETCHED)

    assert page["person_slug"] == "4268-rajnath-singh"
    assert page["offices"] == [
        minister("cabinet_minister", {"defence": "Ministry of Defence"}, "2024-06-09", history_page(4268))
    ]


def test_a_minister_can_hold_two_levels_at_once(engine: Engine) -> None:
    site = with_offices(engine)

    # Jitendra Singh: Independent Charge of two Ministries, and under the Prime Minister in four others.
    assert site.get("/members/4718-udhampur-jammu-and-kashmir", FETCHED)["offices"] == [
        minister(
            "minister_of_state_independent_charge",
            {"earth-sciences": "Ministry of Earth Sciences", "science-and-technology": "Ministry of Science and Technology"},
            "2024-06-09",
            history_page(4718),
        ),
        minister(
            "minister_of_state",
            {
                "department-of-atomic-energy": "Department of Atomic Energy",
                "department-of-space": "Department of Space",
                "personnel-public-grievances-and-pensions": "Ministry of Personnel, Public Grievances and Pensions",
                "prime-minister-s-office": "Prime Minister's Office",
            },
            "2024-06-09",
            history_page(4718),
        ),
    ]
    prime_minister = site.get("/members/4589-varanasi-uttar-pradesh", FETCHED)["offices"]
    assert [(o["level"], len(o["ministries"])) for o in prime_minister] == [("prime_minister", 3)]


def test_the_speaker_and_the_leader_of_the_opposition_come_from_their_pages(engine: Engine) -> None:
    site = with_offices(engine)
    speaker_page = "https://sansad.in/ls/about/speaker"

    # The page also gives Om Birla's 17th Lok Sabha term, "19 June 2019 - 24 June 2024":
    # it ended as the 18th first sat (Constitution, art. 94), so it is not one of its Offices.
    assert site.get(KOTA, FETCHED)["offices"] == [
        {
            "kind": "speaker",
            "level": None,
            "ministries": [],
            "first_date": "2024-06-26",
            "last_date": None,
            "end_not_published": False,
            "source": source(speaker_page),
        },
    ]
    assert site.get("/members/4074-rae-bareli-uttar-pradesh", FETCHED)["offices"] == [
        {
            "kind": "leader_of_the_opposition",
            "level": None,
            "ministries": [],
            "first_date": "2024-06-09",
            "last_date": None,
            "end_not_published": False,
            "source": source("https://sansad.in/ls/about/leader-of-opposition"),
        }
    ]


def test_a_vacant_office_and_an_undated_end_are_reported_not_guessed(
    engine: Engine, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.INFO, logger="doge.loader"):
        site = with_offices(engine, read_log=True)

    assert "deputy_speaker: no present holder: The position of Deputy Speaker has been vacant since May 2019." in (
        caplog.messages
    )
    with engine.connect() as connection:
        assert connection.execute(select(func.count()).where(office.c.kind == OfficeKind.DEPUTY_SPEAKER)).scalar() == 0
    # Dharmendra Pradhan's history leaves his Education Office open, but the Council of
    # Ministers list no longer names him: it is over, and its end is not published. It is
    # loaded with its first day, and no end date is made up.
    assert [m for m in caplog.messages if m.startswith("LS 3999")] == [
        "LS 3999 is not in the Council of Ministers list, but their position history gives no end to their "
        "Office as cabinet_minister since 2024-06-09; it is loaded with its end date not published"
    ]
    education = {"education": "Ministry of Education"}
    assert site.get(SAMBALPUR, FETCHED)["offices"] == [
        minister("cabinet_minister", education, "2024-06-09", history_page(3999)) | {"end_not_published": True}
    ]
    # It is not held today, so he is not among the Ministers who answer for Education.
    assert "Dharmendra Pradhan" not in names(site.get("/ministries/education", FETCHED))
    # Nothing else in the 18th Lok Sabha's answers is in doubt.
    assert [r for r in caplog.records if r.levelno >= logging.WARNING and "3999" not in r.getMessage()] == []


def test_a_ministry_page_names_its_ministers_today(engine: Engine) -> None:
    site = with_offices(engine)
    council = source("https://sansad.in/ls/members/in-council-of-ministers")

    defence = site.get("/ministries/defence", FETCHED)

    assert defence == {
        "slug": "defence",
        "name": "Ministry of Defence",
        "ministers": [
            {
                "person": {"slug": "4268-rajnath-singh", "name": "Rajnath Singh"},
                "level": "cabinet_minister",
                "first_date": "2024-06-09",
                "source": source(history_page(4268)),
            },
            {
                "person": {"slug": "5117-sanjay-seth", "name": "Sanjay Seth"},
                "level": "minister_of_state",
                "first_date": "2024-06-09",
                "source": source(history_page(5117)),
            },
        ],
        "source": council,
        # The Bills are not loaded.
        "bills": [],
        "bills_sources": [],
        # Questions come with the questions step.
        "questions": None,
    }
    ministries = site.get("/ministries", FETCHED)
    assert ministries["source"] == council
    # In order of subject, departments among them; each with someone who answers for it.
    names = [m["name"] for m in ministries["ministries"]]
    assert len(names) == 56
    assert names[:3] == ["Ministry of Agriculture and Farmers Welfare", "Department of Atomic Energy", "Ministry of Ayush"]
    assert all(m["ministers"] for m in ministries["ministries"])
    site.get("/ministries/no-such-ministry", FETCHED, status=404)


def test_a_rajya_sabha_minister_gets_a_person_page_with_no_record(engine: Engine) -> None:
    # Only her and the Prime Minister, whose history gives the terms of each Council, and
    # one Member, so that only photos with a saved stand-in are fetched.
    council = saved(COUNCIL)
    council.body[:] = [e for e in council.body if e["mpsno"] in (2288, 4589)]
    responses = [r for r in saved_offices() if r.url != council.url]
    site = Site(engine, only(saved(MEMBERS), 5814), saved(VACANT), council, *responses, saved(PHOTO), saved(RS_PHOTO))
    load_members(engine, site.client(FETCHED))
    load_offices(engine, site.client(FETCHED))
    assert load_photos(engine, site.client(at("2026-12-18 10:18"))) == 2

    page = site.get(SITHARAMAN, FETCHED)

    assert page == {
        "slug": "rs-2288-nirmala-sitharaman",
        "name": "Nirmala Sitharaman",  # "Smt." is left out, as on Member pages
        "house": "RS",
        "photo": source(
            "https://sansad.in/getFile/newmembers/photos/P2288.jpg?source=rajyasabha",
            at("2026-12-18 10:18"),
            "Rajya Sabha Secretariat",
        ),
        "memberships": [],
        "offices": [
            {
                "kind": "minister",
                "level": "cabinet_minister",
                "ministries": [
                    {"slug": "corporate-affairs", "name": "Ministry of Corporate Affairs"},
                    {"slug": "finance", "name": "Ministry of Finance"},
                ],
                "first_date": "2024-06-09",
                "last_date": None,
                "end_not_published": False,
                "source": source("https://sansad.in/rs/members/biography/2288", credit="Rajya Sabha Secretariat"),
            }
        ],
        "profile_url": "https://sansad.in/rs/members/biography/2288",
        "source": source("https://sansad.in/ls/members/in-council-of-ministers"),
        # The Bills are not loaded.
        "bills_in_charge": [],
        "bills_sources": [],
    }
    photo = TestClient(create_app(engine, FETCHED)).get("/people/rs-2288/photo")
    assert photo.status_code == 200
    assert photo.content == saved(RS_PHOTO).content
    # She has a Person page, and no Member page: the numbers of the two Houses are apart.
    site.get("/people/2288", FETCHED, status=404)
    assert site.get("/ministries/finance", FETCHED)["ministers"][0]["person"] == {
        "slug": "rs-2288-nirmala-sitharaman",
        "name": "Nirmala Sitharaman",
    }


def test_a_person_page_gathers_their_memberships_and_offices(engine: Engine) -> None:
    site = with_offices(engine)

    page = site.get("/people/4716-om-birla", FETCHED)

    assert page["house"] == "LS"
    assert page["memberships"] == [
        {
            "slug": "4716-kota-rajasthan",
            "lok_sabha": 18,
            "constituency": {"name": "Kota", "state": "Rajasthan", "state_slug": "rajasthan", "slug": "kota-rajasthan"},
            "sitting": True,
        }
    ]
    assert page["offices"] == site.get(KOTA, FETCHED)["offices"]
    assert page["profile_url"] == history_page(4716)
    assert page["source"] == source(history_page(4716))
    # The address is found by its number, so an older name in it still finds the Person.
    assert site.get("/people/4716", FETCHED)["slug"] == "4716-om-birla"
    assert site.get("/people/4716-someone-else", FETCHED)["slug"] == "4716-om-birla"
    for missing in ("/people/rs-4716", "/people/99999", "/people/om-birla"):
        site.get(missing, FETCHED, status=404)


# A made-up Member, standing in a vacant seat, so that no real person is given an Office
# they never held: no Member of the 18th Lok Sabha became a Minister partway through it.
MADE_UP = 99999
MADE_UP_PAGE = "/members/99999-basirhat-west-bengal"
MADE_UP_HISTORY = "https://sansad.in/api_ls/member/positionHeld?mpCode=99999"


def with_made_up_member(engine: Engine) -> Site:
    """The saved answers with a made-up Member for Basirhat, which is really vacant, and
    their position history; loaded at FETCHED, when they hold no Office."""
    members, vacant = saved(MEMBERS), saved(VACANT)
    made_up = entry(members, 5814) | {
        "mpsno": MADE_UP,
        "initial": None,
        "firstName": "Made-up",
        "lastName": "Member",
        "mpFirstLastName": "Made-up Member",
        "mpLastFirstName": "Member, Made-up",
        "stateName": "West Bengal",
        "constName": "Basirhat",
        "imageUrl": None,
    }
    members.body["membersDtoList"].append(made_up)
    members.body["metaDatasDto"]["totalElements"] += 1
    vacant.body[:] = [v for v in vacant.body if v["constituency"] != "Basirhat"]
    history = SavedResponse(
        MADE_UP_HISTORY, FETCHED.now(), 200, body=[{"period": "June 2024", "positionHeld": "Elected to 18th Lok Sabha"}]
    )
    site = Site(engine, members, vacant, *saved_offices(), history)
    load_members(engine, site.client(FETCHED))
    load_offices(engine, site.client(FETCHED))
    return site


def test_a_member_who_becomes_a_minister_partway_through_the_term(engine: Engine) -> None:
    site = with_made_up_member(engine)
    assert site.get(MADE_UP_PAGE, FETCHED)["offices"] == []

    # On 5 Jan 2027 the Council of Ministers list names them a Minister of State, and
    # their history gives the Ministry and the day.
    joined = at("2027-01-05 10:00")
    council: list[dict[str, Any]] = answer(site, "getInCouncilOfMinisters").body
    council.append(council_entry(site, 5552) | {"mpsno": MADE_UP, "fullName": "Made-up Member", "photoUrl": None})
    history: list[dict[str, Any]] = answer(site, MADE_UP_HISTORY).body
    history.insert(0, {"period": "05-Jan-2027 - ", "positionHeld": "Union Minister of State in the Ministry of Tourism"})
    load_offices(engine, site.client(joined))

    tourism = {"slug": "tourism", "name": "Ministry of Tourism"}
    assert site.get(MADE_UP_PAGE, joined)["offices"] == [
        {
            "kind": "minister",
            "level": "minister_of_state",
            "ministries": [tourism],
            "first_date": "2027-01-05",
            "last_date": None,
            "end_not_published": False,
            "source": source(history_page(MADE_UP), joined),
        }
    ]
    assert names(site.get("/ministries/tourism", joined)) == ["Gajendra Singh Shekhawat", "Made-up Member", "Suresh Gopi"]
    assert "Made-up Member" not in names(site.get("/ministries/tourism", at("2027-01-04 10:00")))

    # On 1 Mar 2027 they are gone from the list, and their history closes the Office.
    left = at("2027-03-01 10:00")
    council.remove(council_entry(site, MADE_UP))
    history[0]["period"] = "05-Jan-2027 - 28-Feb-2027"
    load_offices(engine, site.client(left))

    assert [(o["first_date"], o["last_date"]) for o in site.get(MADE_UP_PAGE, left)["offices"]] == [
        ("2027-01-05", "2027-02-28")
    ]
    assert "Made-up Member" not in names(site.get("/ministries/tourism", left))
    # A figure that does not apply to Ministers is measured over their Sittings outside it.
    with engine.connect() as connection:
        offices = held_offices(connection)[MADE_UP]
    sittings = [date(2026, 12, 1), date(2027, 2, 1), date(2027, 3, 10)]
    measured = measure_over(sittings, offices, not_while={OfficeKind.MINISTER})
    assert measured.sittings == (date(2026, 12, 1), date(2027, 3, 10))
    assert [(n.office.first_date, n.sittings) for n in measured.not_applicable] == [
        (date(2027, 1, 5), (date(2027, 2, 1),))
    ]


def names(ministry: dict[str, Any]) -> list[str]:
    """The names of a Ministry's Ministers, as its page lists them."""
    return [m["person"]["name"] for m in ministry["ministers"]]


def test_an_answer_that_cannot_be_trusted_leaves_the_offices_loaded(engine: Engine) -> None:
    site = with_offices(engine)
    before = site.get(LUCKNOW, FETCHED)["offices"]

    council_entry(site, 4268)["position"] = "Deputy Prime Minister"
    with pytest.raises(ShapeChanged, match="Deputy Prime Minister"):
        load_offices(engine, site.client(at("2026-12-19 06:00")))
    assert site.get(LUCKNOW, FETCHED)["offices"] == before

    # Without the Prime Minister, whose terms tell which old Offices are over, nothing is read.
    council_entry(site, 4268)["position"] = "Cabinet Minister"
    entries: list[dict[str, Any]] = answer(site, "getInCouncilOfMinisters").body
    entries.remove(council_entry(site, 4589))
    with pytest.raises(ShapeChanged, match="names no Prime Minister"):
        load_offices(engine, site.client(at("2026-12-19 06:00")))
    assert site.get(LUCKNOW, FETCHED)["offices"] == before


def requests_since(engine: Engine, before_id: int) -> list[str]:
    """The URLs archived in raw_response after `before_id`, in request order."""
    with engine.connect() as connection:
        return list(
            connection.execute(
                select(raw_response.c.url).where(raw_response.c.id > before_id).order_by(raw_response.c.id)
            ).scalars()
        )


def last_raw_id(engine: Engine) -> int:
    with engine.connect() as connection:
        return int(connection.execute(select(func.coalesce(func.max(raw_response.c.id), 0))).scalar_one())


def office_rows(engine: Engine) -> dict[str, Any]:
    """Every stored Office row with its Person number and Ministry slugs, ignoring timestamps."""
    with engine.connect() as connection:
        people = {
            row.id: (row.mpsno, row.rs_mpsno, row.name, row.photo_url)
            for row in connection.execute(
                select(person.c.id, person.c.mpsno, person.c.rs_mpsno, person.c.name, person.c.photo_url)
            )
        }
        ministries = {row.id: (row.slug, row.name) for row in connection.execute(select(ministry))}
        links: dict[int, list[str]] = {}
        for office_id, ministry_id in connection.execute(select(office_ministry.c.office_id, office_ministry.c.ministry_id)):
            links.setdefault(office_id, []).append(ministries[ministry_id][0])
        offices = sorted(
            [
                (
                    people[row.person_id][:2],
                    row.kind,
                    row.level,
                    row.first_date,
                    row.last_date,
                    row.end_not_published,
                    row.source_url,
                    tuple(sorted(links.get(row.id, ()))),
                )
                for row in connection.execute(select(office))
            ],
            key=lambda r: (r[0][0] or -1, r[0][1] or -1, r[1], r[2] or "", r[3], r[4] or date.min, r[5], r[6], r[7]),
        )
        return {
            "people": sorted(people.values(), key=lambda r: (r[0] or -1, r[1] or -1, r[2], r[3] or "")),
            "ministries": sorted(ministries.values()),
            "offices": offices,
        }


def run_offices(site: Site, when: str) -> tuple[int, list[str]]:
    before = last_raw_id(site.engine)
    count = load_offices(site.engine, site.client(at(when)))
    return count, requests_since(site.engine, before)


def position_urls(urls: list[str]) -> list[str]:
    return [url for url in urls if "/positionHeld?" in url or "/position-held?" in url]


def test_unchanged_next_day_makes_four_requests_and_keeps_stored_rows(engine: Engine) -> None:
    site = Site(engine, saved(MEMBERS), saved(VACANT), *saved_offices())
    load_members(engine, site.client(FETCHED))
    first_count, first_urls = run_offices(site, "2026-12-18 10:17")
    assert len(position_urls(first_urls)) == 555
    assert len(first_urls) == 559
    with engine.connect() as connection:
        recorded_sources = connection.execute(
            select(func.count()).where(record_source.c.record_type.startswith(POSITIONS_HELD_SOURCES))
        ).scalar_one()
    assert recorded_sources == 555
    baseline = office_rows(engine)
    before_offices = site.get(LUCKNOW, FETCHED)["offices"]

    # Next day (and even 6 days later, earlier in the IST day): only the 4 pages are read.
    for day in ("2026-12-19 05:30", "2026-12-24 05:30"):
        count, urls = run_offices(site, day)
        assert count == first_count
        assert len(urls) == 4
        assert position_urls(urls) == []
        assert office_rows(engine) == baseline
        assert site.get(LUCKNOW, at(day))["offices"] == before_offices


def test_council_changes_and_member_changes_refetch_only_the_affected_holder(engine: Engine) -> None:
    site = with_made_up_member(engine)
    baseline_count = office_rows(engine)["offices"]

    # New Minister added to Council of Ministers on Day 2: only that holder's history is read.
    council: list[dict[str, Any]] = answer(site, "getInCouncilOfMinisters").body
    council.append(council_entry(site, 5552) | {"mpsno": MADE_UP, "fullName": "Made-up Member", "photoUrl": None})
    history: list[dict[str, Any]] = answer(site, MADE_UP_HISTORY).body
    history.insert(0, {"period": "19-Dec-2026 - ", "positionHeld": "Union Minister of State in the Ministry of Tourism"})
    _, urls = run_offices(site, "2026-12-19 05:30")
    assert position_urls(urls) == [MADE_UP_HISTORY]
    assert len(urls) == 5
    assert [o["level"] for o in site.get(MADE_UP_PAGE, at("2026-12-19 05:30"))["offices"]] == ["minister_of_state"]
    # Day 3: quiet again (4 requests).
    _, urls = run_offices(site, "2026-12-20 05:30")
    assert len(urls) == 4

    # Rank change (MoS -> Cabinet Minister): only that holder's history is read.
    council_entry(site, MADE_UP)["position"] = "Cabinet Minister"
    history[0] = {"period": "19-Dec-2026 - ", "positionHeld": "Union Cabinet Minister of Tourism"}
    _, urls = run_offices(site, "2026-12-21 05:30")
    assert position_urls(urls) == [MADE_UP_HISTORY]
    assert len(urls) == 5
    assert [o["level"] for o in site.get(MADE_UP_PAGE, at("2026-12-21 05:30"))["offices"]] == ["cabinet_minister"]
    _, urls = run_offices(site, "2026-12-22 05:30")
    assert len(urls) == 4

    # Removed from Council of Ministers: only that holder's history is read and closed.
    council.remove(council_entry(site, MADE_UP))
    history[0]["period"] = "19-Dec-2026 - 22-Dec-2026"
    _, urls = run_offices(site, "2026-12-23 05:30")
    assert position_urls(urls) == [MADE_UP_HISTORY]
    assert len(urls) == 5
    assert [(o["first_date"], o["last_date"]) for o in site.get(MADE_UP_PAGE, at("2026-12-23 05:30"))["offices"]] == [
        ("2026-12-19", "2026-12-22")
    ]
    _, urls = run_offices(site, "2026-12-24 05:30")
    assert len(urls) == 4
    assert len(office_rows(engine)["offices"]) == len(baseline_count) + 1


def test_member_sitting_flip_and_new_member_refetch_only_that_holder(engine: Engine) -> None:
    site = with_offices(engine, read_log=True)

    # Member 5814 flips from Sitting to Died on Day 2.
    members = answer(site, "api_ls/member?loksabha=18&size=600&page=1&locale=en")
    entry(members, 5814)["status"] = "Died"
    load_members(engine, site.client(at("2026-12-19 05:30")))
    _, urls = run_offices(site, "2026-12-19 05:30")
    assert position_urls(urls) == ["https://sansad.in/api_ls/member/positionHeld?mpCode=5814"]
    assert len(urls) == 5
    # Day 3: sitting status matches the snapshot from when 5814 was last read -> 4 requests.
    load_members(engine, site.client(at("2026-12-20 05:30")))
    _, urls = run_offices(site, "2026-12-20 05:30")
    assert len(urls) == 4

    # New Member added in a by-election on Day 4: only the new Member is read.
    new_member = entry(members, 5814) | {
        "mpsno": MADE_UP,
        "firstName": "Made-up",
        "lastName": "Member",
        "mpFirstLastName": "Made-up Member",
        "mpLastFirstName": "Member, Made-up",
        "stateName": "West Bengal",
        "constName": "Basirhat",
        "imageUrl": None,
        "status": "Sitting",
    }
    members.body["membersDtoList"].append(new_member)
    members.body["metaDatasDto"]["totalElements"] += 1
    vacant = next(r for r in site.transport.saved if "vacantConstituency" in r.url)
    vacant.body[:] = [v for v in vacant.body if v["constituency"] != "Basirhat"]
    site.transport.saved = [
        SavedResponse(
            MADE_UP_HISTORY, FETCHED.now(), 200, body=[{"period": "December 2026", "positionHeld": "Elected to 18th Lok Sabha"}]
        ),
        *site.transport.saved,
    ]
    load_members(engine, site.client(at("2026-12-21 05:30")))
    _, urls = run_offices(site, "2026-12-21 05:30")
    assert position_urls(urls) == [MADE_UP_HISTORY]
    assert len(urls) == 5


def test_weekly_reconciliation_catches_silent_edit_on_seventh_ist_day(engine: Engine) -> None:
    site = with_made_up_member(engine)
    # Silent Secretariat edit to MADE_UP's position history with no Council or Member change.
    history: list[dict[str, Any]] = answer(site, MADE_UP_HISTORY).body
    history.insert(0, {"period": "18-Dec-2026 - 19-Dec-2026", "positionHeld": "Union Minister of State in the Ministry of Tourism"})

    # Day 6 (2026-12-24 05:30): not yet due -> edit not seen yet, only 4 requests.
    _, urls = run_offices(site, "2026-12-24 05:30")
    assert len(urls) == 4
    assert site.get(MADE_UP_PAGE, at("2026-12-24 05:30"))["offices"] == []

    # Day 7 by IST date (2026-12-25 05:30, even though earlier in the day than 10:17): full sweep.
    _, urls = run_offices(site, "2026-12-25 05:30")
    assert len(position_urls(urls)) == 556
    assert len(urls) == 560
    assert [(o["first_date"], o["last_date"]) for o in site.get(MADE_UP_PAGE, at("2026-12-25 05:30"))["offices"]] == [
        ("2026-12-18", "2026-12-19")
    ]
    # Next day (2026-12-26 05:30): back to 4 requests.
    _, urls = run_offices(site, "2026-12-26 05:30")
    assert len(urls) == 4


def test_all_offices_forces_full_refresh_and_matches_baseline(
    engine: Engine, database_url: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    site = with_offices(engine)
    baseline = office_rows(engine)
    history = next(r for r in saved_offices() if r.url.endswith("/positionHeld?mpCode=4268"))
    history.body.insert(
        0, {"period": "01-Jan-2025 - 02-Jan-2025", "positionHeld": "Union Cabinet Minister of Tourism"}
    )
    edited = tmp_path / "edited.json"
    edited.write_text(json.dumps({"url": history.url, "fetched_at": FETCHED.now().isoformat(), "status": 200, "body": history.body}))
    replay = [f"--replay={path}" for path in (edited, FIXTURES / COUNCIL, FIXTURES / POSITIONS, *(FIXTURES / name for name in OFFICE_PAGES))]
    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setenv("DOGE_FIXED_NOW", at("2026-12-18 12:00").now().isoformat())

    before = last_raw_id(engine)
    loader.main(["offices", *replay])
    assert len(requests_since(engine, before)) == 4
    assert office_rows(engine) == baseline

    before = last_raw_id(engine)
    loader.main(["offices", "--all-offices", *replay])
    assert len(position_urls(requests_since(engine, before))) == 555
    assert len(site.get(LUCKNOW, at("2026-12-18 12:00"))["offices"]) == 2


def test_all_offices_without_the_offices_step_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        loader.main(["papers", "--all-offices"])
    assert "--all-offices needs the offices step" in capsys.readouterr().err


def test_dropped_member_offices_are_removed_without_touching_kept_holders(engine: Engine) -> None:
    site = with_offices(engine)
    baseline = office_rows(engine)
    # Remove Rajnath Singh (4268) from the member table to simulate him leaving the 18th LS list.
    with engine.begin() as connection:
        mid = connection.execute(select(member.c.id).where(member.c.mpsno == 4268)).scalar_one()
        connection.execute(delete(party_snapshot).where(party_snapshot.c.member_id == mid))
        connection.execute(delete(member).where(member.c.id == mid))

    count, urls = run_offices(site, "2026-12-19 05:30")
    assert position_urls(urls) == []
    assert len(urls) == 4
    assert count == len(baseline["offices"]) - 1
    assert all(o[0] != (4268, None) for o in office_rows(engine)["offices"])
    assert [o for o in office_rows(engine)["offices"] if o[0] == (4716, None)] == [
        o for o in baseline["offices"] if o[0] == (4716, None)
    ]
