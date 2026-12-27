"""Loading Attendance: what the register's codes count as, and how disagreements between
the attendance lists, the Member list, the position histories and the Offices are
reported, never corrected. Each test loads every saved answer of 18 Dec 2026, some of
them edited in the test."""

from __future__ import annotations

import json
import logging
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine, Text, delete, func, insert, literal_column, select

from doge import loader
from doge.db import attendance, member, party_snapshot, raw_response, sitting
from doge.loader import load_attendance, load_members, load_sessions
from doge.sansad import AttendanceDayCount, SavedResponse, ShapeChanged
from tests.conftest import (
    ATTENDANCE,
    ATTENDANCE_LIST,
    CALENDAR,
    COUNCIL,
    FETCHED,
    FIXTURES,
    MEMBERS,
    OFFICE_PAGES,
    POSITIONS,
    VACANT,
    Site,
    at,
    entry,
    recorded,
    saved,
    saved_attendance,
    saved_offices,
)

DHARMAPURI = "/members/5814-dharmapuri-tamil-nadu"  # Mani A
MANI_A = 5814
MONTHWISE = "getMemberAttendanceMonthWise"


def monthwise_url(session: int) -> str:
    return f"https://sansad.in/api_ls/member/getMemberAttendanceMonthWise?loksabha=18&session={session}&locale=en"


def monthwise_from(answers: list[SavedResponse], *, when: str = "2026-12-19 05:30") -> list[SavedResponse]:
    """MonthWise summary answers matching a set of attendance lists: counts only S and NS."""
    by_session: dict[int, list[dict[str, Any]]] = {}
    for answer in answers:
        session = int(answer.url.split("session=")[1].split("&")[0])
        counts = Counter(e["attendanceStatus"] for e in answer.body)
        by_session.setdefault(session, []).append(
            {"dateOfAttendance": day_of(answer.url), "presentCount": counts["S"], "absentCount": counts["NS"]}
        )
    return [
        SavedResponse(monthwise_url(session), at(when).now(), 200, body=rows)
        for session, rows in sorted(by_session.items())
    ]


def summaries_archived(engine: Engine) -> list[int]:
    """The Session of each MonthWise summary asked for so far, in the order asked."""
    asked = select(raw_response.c.url).where(raw_response.c.url.contains(MONTHWISE)).order_by(raw_response.c.id)
    with engine.connect() as connection:
        return [int(url.split("session=")[1].split("&")[0]) for url in connection.execute(asked).scalars()]


def day_list(day: str) -> SavedResponse:
    """A fresh copy of one Sitting's saved attendance list, written YYYY-MM-DD."""
    return next(r for r in saved_attendance() if r.url.endswith(f"dateOfAttendance={day.replace('-', '/')}&locale=en"))


def line(answer: SavedResponse, mpsno: int) -> dict[str, Any]:
    entries: list[dict[str, Any]] = answer.body
    return next(e for e in entries if e["mpsno"] == mpsno)


def days_coded(mpsno: int, code: str) -> list[str]:
    """The Sittings on which the saved lists give a Member a code, in date order."""
    return [
        r.url.split("dateOfAttendance=")[1][:10].replace("/", "-")
        for r in saved_attendance()
        if any(e["mpsno"] == mpsno and e["attendanceStatus"] == code for e in r.body)
    ]


def test_disagreements_with_the_histories_and_offices_are_reported_and_the_lists_loaded(
    engine: Engine, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.WARNING, logger="doge.loader"):
        site = recorded(engine)

    reported = [r.getMessage() for r in caplog.records if r.funcName.startswith(("_check", "load_attendance"))]
    assert reported == [
        # Every other Member who joined late or left early agrees with their history: the
        # by-elections at Wayanad, Nanded and Nagaon, four deaths and one other resignation.
        "LS 5108 last sat on 2026-03-23 by the attendance lists, but their position history says "
        "'Resigned his seat from Nagaon Parliamentary Constituency of Assam, w.e.f 20-Mar-2026', '20-Mar-2026'",
        # The Leader of the Opposition and the Speaker were coded as signing or not in
        # Sessions 1 and 2, and "not required" only from Session 3.
        "LS 4074 is coded as signing or not on 22 Sittings, 2024-06-24 to 2024-08-09, while "
        "leader_of_the_opposition; they are counted as the register says",
        "LS 4716 is coded as signing or not on 20 Sittings, 2024-06-26 to 2024-08-09, while speaker; "
        "they are counted as the register says",
    ]
    # The lists are loaded as they are: Pradyut Bordoloi's time runs to 23 Mar 2026.
    nagaon = site.get("/constituencies/nagaon-assam", FETCHED)
    assert [(m["name"], m["time_in_house"]["last_sitting"]) for m in nagaon["members"]][0] == (
        "Pradyut Bordoloi",
        "2026-03-23",
    )


def test_every_code_for_signing_counts_as_signed_and_not_required_counts_in_neither(engine: Engine) -> None:
    site = recorded(engine)
    before = site.get(DHARMAPURI, FETCHED)["attendance"]
    not_signed, signed = days_coded(MANI_A, "NS"), days_coded(MANI_A, "S")
    edited = []
    # Three days on which Mani A did not sign become the register's other ways of signing;
    # a day they signed becomes "not required".
    for day, code in [(not_signed[0], "S*"), (not_signed[1], "S#"), (not_signed[2], "NS@"), (signed[0], "NR")]:
        answer = day_list(day)
        line(answer, MANI_A)["attendanceStatus"] = code
        edited.append(answer)

    site.transport.saved = [*edited, *site.transport.saved]
    load_attendance(engine, site.client(FETCHED), every_list=True)
    after = site.get(DHARMAPURI, FETCHED)["attendance"]

    assert (after["signed"], after["sittings"]) == (before["signed"] + 3 - 1, before["sittings"] - 1)
    # No Office explains the day they were not required to sign.
    assert after["not_required"] == [{"office": None, "sittings": 1}]


def test_the_house_average_leaves_out_a_member_it_never_applies_to(
    engine: Engine, caplog: pytest.LogCaptureFixture
) -> None:
    edited = []
    for answer in saved_attendance():
        line(answer, MANI_A)["attendanceStatus"] = "NR"
        edited.append(answer)

    with caplog.at_level(logging.WARNING, logger="doge.loader"):
        page = recorded(engine, *edited).get(DHARMAPURI, FETCHED)

    assert page["attendance"]["sittings"] == 0
    assert page["attendance"]["not_required"] == [{"office": None, "sittings": 157}]
    assert page["attendance"]["house_average"]["members"] == 487 - 1
    assert (
        "LS 5814 is not required to sign on 157 Sittings, 2024-06-24 to 2026-12-03, while holding no Office loaded"
    ) in caplog.messages


def test_a_member_missing_from_a_list_within_their_time_is_reported(
    engine: Engine, caplog: pytest.LogCaptureFixture
) -> None:
    answer = day_list("2025-02-03")
    answer.body.remove(line(answer, MANI_A))

    with caplog.at_level(logging.WARNING, logger="doge.loader"):
        page = recorded(engine, answer).get(DHARMAPURI, FETCHED)

    # That Sitting is in neither number; their time in the House is unchanged.
    assert page["attendance"]["sittings"] == 157 - 1
    assert page["time_in_house"] == {"first_sitting": "2024-06-24", "last_sitting": "2026-12-03"}
    assert (
        "LS 5814 is missing from the attendance lists of 1 Sittings within their time in the House, "
        "2024-06-24 to 2026-12-03: first on 2025-02-03"
    ) in caplog.messages


def test_a_seat_whose_leaving_day_is_not_published_is_vacant_from_the_first_sitting_without_a_member(
    engine: Engine, caplog: pytest.LogCaptureFixture
) -> None:
    # Nurul Islam's history dates his death only to the month.
    history = next(r for r in saved_offices() if r.url.endswith("/positionHeld?mpCode=4490"))
    died: dict[str, Any] = next(p for p in history.body if p["positionHeld"].startswith("Passed away"))
    died["period"] = "September 2024"

    with caplog.at_level(logging.WARNING, logger="doge.loader"):
        site = recorded(engine, history)

    assert (
        "LS 4490's position history gives ['September 2024'] for their leaving the House, not one day: "
        "a Vacancy after them starts at the first Sitting without a Member"
    ) in caplog.messages
    # No day is guessed: the Vacancy starts at the first Sitting after his last.
    assert site.get("/constituencies/basirhat-west-bengal", FETCHED)["vacancies"] == [
        {"since": "2024-11-25", "since_source": None, "until": None, "sittings": 157 - 22}
    ]


def test_a_list_not_yet_published_is_reported_and_attendance_is_data_up_to_the_one_before(
    engine: Engine, caplog: pytest.LogCaptureFixture
) -> None:
    answer = day_list("2026-12-03")
    answer.body.clear()  # the list answers, but empty

    with caplog.at_level(logging.WARNING, logger="doge.loader"):
        site = recorded(engine, answer)

    assert "No attendance list is published for the Sitting of 2026-12-03 yet" in caplog.messages
    assert site.get(DHARMAPURI, FETCHED)["attendance"]["data_up_to"] == "2026-12-01"
    assert site.get("/sittings/2026-12-03", FETCHED)["attendance"] is None


def test_an_answer_that_cannot_be_trusted_fails_loudly_and_keeps_the_attendance_loaded(engine: Engine) -> None:
    site = recorded(engine)
    before = site.get(DHARMAPURI, FETCHED)

    answer = day_list("2025-02-03")
    line(answer, MANI_A)["attendanceStatus"] = "P"
    site.transport.saved = [answer, *site.transport.saved]
    with pytest.raises(ShapeChanged, match="Member 5814 has an attendance code the register's legend does not give: 'P'"):
        load_attendance(engine, site.client(at("2026-12-19 06:00")), every_list=True)

    assert site.get(DHARMAPURI, FETCHED) == before


def test_another_lok_sabha_s_entries_change_no_page_of_this_one(engine: Engine) -> None:
    site = recorded(engine)
    # Wayanad began vacant and Basirhat fell vacant: their pages count the published Sittings.
    paths = [DHARMAPURI, "/constituencies/wayanad-keralam", "/constituencies/basirhat-west-bengal", "/states/keralam"]
    before = [site.get(path, FETCHED) for path in paths]

    # Mani A sat in the 17th too, by entries before, between and after the 18th's Sittings.
    with engine.begin() as connection:
        now = connection.execute(select(member).where(member.c.mpsno == MANI_A)).one()._asdict()
        del now["id"]
        other = connection.execute(
            insert(member).values(now | {"lok_sabha": 17, "slug": "other"}).returning(member.c.id)
        ).scalar_one()
        party = connection.execute(select(party_snapshot.c.party_id).limit(1)).scalar_one()
        for day in (date(2019, 6, 17), date(2024, 7, 6), date(2024, 9, 28), date(2026, 12, 17)):
            connection.execute(insert(attendance).values(member_id=other, date=day, code="S"))
            connection.execute(insert(party_snapshot).values(member_id=other, date=day, party_id=party))

    assert [site.get(path, FETCHED) for path in paths] == before


def test_one_run_asks_for_each_position_history_once(
    engine: Engine, database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setenv("DOGE_FIXED_NOW", FETCHED.now().isoformat())
    debate_dates = [f"debate-dates-session-{n}-2026-12-18.json" for n in range(1, 10)]
    files = [CALENDAR, *debate_dates, MEMBERS, VACANT, COUNCIL, POSITIONS, *OFFICE_PAGES, ATTENDANCE]

    loader.main(["sessions", "members", "offices", "attendance", *(f"--replay={FIXTURES / name}" for name in files)])

    histories = select(raw_response.c.url).where(raw_response.c.url.contains("/positionHeld?"))
    with engine.connect() as connection:
        asked = connection.execute(histories).scalars().all()
        members = set(connection.execute(select(member.c.mpsno)).scalars())
        vacated = connection.execute(select(func.count()).where(member.c.vacated_on.is_not(None))).scalar_one()
    # The offices step reads every Member's; the attendance step dates the Vacancies by them.
    assert len(asked) == len(set(asked)) == len(members)
    assert vacated > 0


def all_sittings() -> list[str]:
    return [day_of(answer.url) for answer in saved_attendance()]


def day_of(url: str) -> str:
    """The Sitting an attendance list's address is for, written YYYY-MM-DD."""
    return url.split(ATTENDANCE_LIST)[1][:10].replace("/", "-")


def lists_archived(engine: Engine) -> list[str]:
    """The Sitting of each attendance list asked for so far, in the order asked."""
    asked = select(raw_response.c.url).where(raw_response.c.url.contains(ATTENDANCE_LIST)).order_by(raw_response.c.id)
    with engine.connect() as connection:
        return [day_of(url) for url in connection.execute(asked).scalars()]


def read_again(site: Site, when: str, every_list: bool = False) -> list[str]:
    """Runs the attendance step at an IST time, and returns the Sittings whose lists it asked for."""
    before = len(lists_archived(site.engine))
    load_attendance(site.engine, site.client(at(when)), every_list=every_list)
    return lists_archived(site.engine)[before:]


def stored(engine: Engine) -> tuple[set[Any], set[Any]]:
    """Every entry loaded, and the day each vacated seat fell vacant."""
    with engine.connect() as connection:
        entries = connection.execute(select(attendance.c.member_id, attendance.c.date, attendance.c.code)).all()
        vacated = connection.execute(select(member.c.id, member.c.vacated_on)).all()
    return {tuple(row) for row in entries}, {tuple(row) for row in vacated}


def written_in(engine: Engine) -> dict[str, set[str]]:
    """The transactions that wrote each Sitting's entries: unchanged while its rows are left alone."""
    written = select(attendance.c.date, literal_column("attendance.xmin::text", Text)).distinct()
    with engine.connect() as connection:
        rows = connection.execute(written).all()
    found: dict[str, set[str]] = {}
    for day, transaction in rows:
        found.setdefault(day.isoformat(), set()).add(transaction)
    return found


def test_the_next_day_s_run_reads_no_settled_list_and_writes_no_entry(
    engine: Engine, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.WARNING, logger="doge.loader"):
        site = recorded(engine)
        first_reports = [r.getMessage() for r in caplog.records if r.funcName.startswith("_check")][-3:]
        caplog.clear()
        assert lists_archived(engine) == all_sittings()
        loaded, written = stored(engine), written_in(engine)
        page, sitting_page = site.get(DHARMAPURI, FETCHED), site.get("/sittings/2025-02-03", FETCHED)

        site.transport.saved = [*monthwise_from(saved_attendance()), *site.transport.saved]
        assert read_again(site, "2026-12-19 05:30") == []

    assert summaries_archived(engine) == list(range(1, 9))
    assert (stored(engine), written_in(engine)) == (loaded, written)
    # The pages still date the lists by when they were really read.
    assert site.get(DHARMAPURI, FETCHED) == page
    assert site.get("/sittings/2025-02-03", FETCHED) == sitting_page
    # The Members' times and the Offices are checked against the stored entries all the same.
    assert caplog.messages == first_reports


def test_new_unpublished_and_recent_lists_are_read_every_day(engine: Engine) -> None:
    # On 14 Dec the debate dates do not give the Sitting of 3 Dec yet, and one old list is empty.
    debates = saved("debate-dates-session-8-2026-12-18.json")
    debates.body.remove("2026-12-03")
    unpublished = day_list("2025-02-03")
    unpublished.body.clear()
    site = recorded(engine, debates, unpublished, attendance_at=at("2026-12-14 05:30"))
    assert lists_archived(engine) == [day for day in all_sittings() if day != "2026-12-03"]
    assert read_again(site, "2026-12-14 12:00") == ["2025-02-03", "2026-11-30", "2026-12-01"]

    # The next day both are out, and a code of 1 Dec, 14 days before, is corrected.
    corrected = day_list("2026-12-01")
    line(corrected, MANI_A)["attendanceStatus"] = "NS@"
    published = [r for r in site.transport.saved if r is not debates and r is not unpublished]
    site.transport.saved = [corrected, *published]
    load_sessions(engine, site.client(at("2026-12-15 05:30")))
    assert read_again(site, "2026-12-15 05:30") == ["2025-02-03", "2026-12-01", "2026-12-03"]

    codes = [e["code"] for e in site.get("/sittings/2026-12-01", FETCHED)["attendance"]["entries"] if e["name"] == "Mani A"]
    assert codes == ["NS@"]
    # What is loaded is what reading every list gives.
    loaded = stored(engine)
    assert read_again(site, "2026-12-15 06:00", every_list=True) == all_sittings()
    assert stored(engine) == loaded


def test_every_list_is_read_again_a_week_later_and_only_a_corrected_sitting_is_written(engine: Engine) -> None:
    site = recorded(engine)
    signed, written = site.get(DHARMAPURI, FETCHED)["attendance"]["signed"], written_in(engine)
    corrected_day = days_coded(MANI_A, "NS")[0]
    corrected = day_list(corrected_day)
    line(corrected, MANI_A)["attendanceStatus"] = "S"
    site.transport.saved = [corrected, *site.transport.saved]

    # Six days on, the correction is not seen yet, whatever the time of day.
    assert read_again(site, "2026-12-24 23:00") == []
    assert site.get(DHARMAPURI, FETCHED)["attendance"]["signed"] == signed

    # The daily run of the seventh day reads every list, though not quite seven days have passed.
    assert read_again(site, "2026-12-25 05:30") == all_sittings()
    after = site.get(DHARMAPURI, FETCHED)["attendance"]
    assert after["signed"] == signed + 1
    assert after["source"]["fetched_at"] == "2026-12-25T05:30:00+05:30"
    now = written_in(engine)
    assert [day for day in written if now[day] != written[day]] == [corrected_day]

    assert read_again(site, "2026-12-26 05:30") == []


def test_a_member_loaded_after_the_lists_that_name_them_gets_their_entries(engine: Engine) -> None:
    members = saved(MEMBERS)
    members.body["membersDtoList"].remove(entry(members, MANI_A))
    members.body["metaDatasDto"]["totalElements"] -= 1
    site = recorded(engine, members)
    site.get(DHARMAPURI, FETCHED, status=404)

    site.transport.saved = [r for r in site.transport.saved if r is not members]
    load_members(engine, site.client(at("2026-12-19 05:30")))
    assert read_again(site, "2026-12-19 05:30") == all_sittings()

    page = site.get(DHARMAPURI, FETCHED)
    assert page["time_in_house"] == {"first_sitting": "2024-06-24", "last_sitting": "2026-12-03"}
    assert read_again(site, "2026-12-20 05:30") == []


def test_a_member_who_has_not_sat_yet_does_not_have_every_list_read_every_day(engine: Engine) -> None:
    edited = saved_attendance()
    for answer in edited:
        answer.body.remove(line(answer, MANI_A))
    site = recorded(engine, *edited)

    # The lists were read the day the Member was first loaded, perhaps before that, so once more.
    assert read_again(site, "2026-12-19 05:30") == all_sittings()
    assert read_again(site, "2026-12-20 05:30") == []


def test_stored_entries_that_no_longer_belong_are_removed_without_reading_their_lists(engine: Engine) -> None:
    site = recorded(engine)
    with engine.begin() as connection:
        # The debate dates no longer give a Sitting, and Mani A comes to hold a second
        # Membership, so the lists do not say which one their entries are for.
        connection.execute(delete(sitting).where(sitting.c.date == date(2025, 2, 3)))
        now = connection.execute(select(member).where(member.c.mpsno == MANI_A)).one()._asdict()
        del now["id"]
        other = select(member.c.constituency_id).where(member.c.mpsno != MANI_A).limit(1).scalar_subquery()
        connection.execute(insert(member).values(now | {"slug": "second", "sitting": False, "constituency_id": other}))

    assert read_again(site, "2026-12-19 05:30") == []

    entries, _ = loaded = stored(engine)
    with engine.connect() as connection:
        mani_a = set(connection.execute(select(member.c.id).where(member.c.mpsno == MANI_A)).scalars())
    assert not [e for e in entries if e[1] == date(2025, 2, 3) or e[0] in mani_a]
    read_again(site, "2026-12-19 06:00", every_list=True)
    assert stored(engine) == loaded


def test_all_attendance_reads_every_list_however_recently_it_was_read(
    engine: Engine, database_url: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    site = recorded(engine)
    signed = site.get(DHARMAPURI, FETCHED)["attendance"]["signed"]
    corrected = day_list(days_coded(MANI_A, "NS")[0])
    line(corrected, MANI_A)["attendanceStatus"] = "S"
    first = tmp_path / "corrected.json"
    first.write_text(
        json.dumps({"url": corrected.url, "fetched_at": "2026-12-18T12:00:00+05:30", "status": 200, "body": corrected.body})
    )
    replay = [f"--replay={path}" for path in (first, FIXTURES / ATTENDANCE, FIXTURES / POSITIONS)]
    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setenv("DOGE_FIXED_NOW", at("2026-12-18 12:00").now().isoformat())

    loader.main(["attendance", *replay])
    assert lists_archived(engine) == all_sittings()
    assert site.get(DHARMAPURI, FETCHED)["attendance"]["signed"] == signed

    loader.main(["attendance", "--all-attendance", *replay])
    assert lists_archived(engine) == all_sittings() * 2
    assert site.get(DHARMAPURI, FETCHED)["attendance"]["signed"] == signed + 1


def test_all_attendance_without_the_attendance_step_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        loader.main(["papers", "--all-attendance"])
    assert "--all-attendance needs the attendance step" in capsys.readouterr().err


def test_monthwise_summary_counts_exclude_ns_at_and_nr_and_match_every_fixture_sitting(engine: Engine) -> None:
    answers = saved_attendance()
    # Session 1, 2, 4 and 7 all contain NS@ entries in the saved fixtures.
    assert any(e["attendanceStatus"] == "NS@" for a in answers if "session=1&" in a.url for e in a.body)
    assert any(e["attendanceStatus"] == "NR" for a in answers if "session=1&" in a.url for e in a.body)
    site = Site(engine, *monthwise_from(answers))
    client = site.client(FETCHED)
    for session in range(1, 9):
        summary = client.attendance_session_counts(session).value
        for answer in (a for a in answers if f"session={session}&" in a.url):
            counts = Counter(e["attendanceStatus"] for e in answer.body)
            assert summary[date.fromisoformat(day_of(answer.url))] == AttendanceDayCount(counts["S"], counts["NS"])


def test_monthwise_summary_detects_retroactive_edit_on_old_sitting_the_next_day(engine: Engine) -> None:
    site = recorded(engine)
    signed, written = site.get(DHARMAPURI, FETCHED)["attendance"]["signed"], written_in(engine)
    # Pick a settled Sitting well over 30 days before 2026-12-19 where Mani A was coded NS.
    corrected_day = next(d for d in days_coded(MANI_A, "NS") if d < "2026-11-01")
    answers = saved_attendance()
    corrected = next(a for a in answers if day_of(a.url) == corrected_day)
    line(corrected, MANI_A)["attendanceStatus"] = "S"

    site.transport.saved = [*monthwise_from(answers), corrected, *site.transport.saved]
    assert read_again(site, "2026-12-19 05:30") == [corrected_day]
    assert summaries_archived(engine) == list(range(1, 9))

    after = site.get(DHARMAPURI, FETCHED)["attendance"]
    assert after["signed"] == signed + 1
    now = written_in(engine)
    assert [day for day in written if now[day] != written[day]] == [corrected_day]

    # Once updated, the next day reads no detail lists again.
    assert read_again(site, "2026-12-20 05:30") == []


def test_monthwise_summary_ignores_ns_at_s_star_and_s_hash_in_stored_counts(engine: Engine) -> None:
    answers = saved_attendance()
    # Flip a stored S entry on an old Sitting to S* and another to S#, and keep the summary
    # counting only S and NS; verify the detector treats S* and S# as distinct from S/NS.
    target = "2025-02-03"
    edited = next(a for a in answers if day_of(a.url) == target)
    signed_entries = [e for e in edited.body if e["attendanceStatus"] == "S"]
    signed_entries[0]["attendanceStatus"] = "S*"
    signed_entries[1]["attendanceStatus"] = "S#"
    site = recorded(engine, edited)
    site.transport.saved = [*monthwise_from(answers), *site.transport.saved]

    assert read_again(site, "2026-12-19 05:30") == []
    assert summaries_archived(engine) == list(range(1, 9))


@pytest.mark.parametrize(
    "bad_response",
    [
        SavedResponse(monthwise_url(1), at("2026-12-19 05:30").now(), 503, body={"error": "unavailable"}),
        SavedResponse(monthwise_url(1), at("2026-12-19 05:30").now(), 200, body={"unexpected": []}),
        SavedResponse(
            monthwise_url(1),
            at("2026-12-19 05:30").now(),
            200,
            body=[{"dateOfAttendance": "2024/06/24", "presentCount": 445, "absentCount": 31}],
        ),
        SavedResponse(
            monthwise_url(1),
            at("2026-12-19 05:30").now(),
            200,
            body=[{"dateOfAttendance": "2024-06-24", "presentCount": True, "absentCount": 31}],
        ),
        SavedResponse(
            monthwise_url(1),
            at("2026-12-19 05:30").now(),
            200,
            body=[{"dateOfAttendance": "2024-06-24", "presentCount": -1, "absentCount": 31}],
        ),
        SavedResponse(
            monthwise_url(1),
            at("2026-12-19 05:30").now(),
            200,
            body=[
                {"dateOfAttendance": "2024-06-24", "presentCount": 445, "absentCount": 31},
                {"dateOfAttendance": "2024-06-24", "presentCount": 444, "absentCount": 32},
            ],
        ),
    ],
)
def test_monthwise_summary_error_or_shape_change_falls_back_without_failing(
    engine: Engine, caplog: pytest.LogCaptureFixture, bad_response: SavedResponse
) -> None:
    site = recorded(engine)
    others = [r for r in monthwise_from(saved_attendance()) if not r.url.endswith("session=1&locale=en")]
    site.transport.saved = [bad_response, *others, *site.transport.saved]

    with caplog.at_level(logging.WARNING, logger="doge.loader"):
        assert read_again(site, "2026-12-19 05:30") == []

    assert any("Could not read attendance summary for Session 1" in m for m in caplog.messages)


def test_monthwise_summary_missing_a_sitting_refetches_that_sitting(
    engine: Engine, caplog: pytest.LogCaptureFixture
) -> None:
    site = recorded(engine)
    summaries = monthwise_from(saved_attendance())
    missing_day = "2025-02-03"
    session_4 = next(s for s in summaries if s.url.endswith("session=4&locale=en"))
    session_4.body[:] = [row for row in session_4.body if row["dateOfAttendance"] != missing_day]
    site.transport.saved = [*summaries, *site.transport.saved]

    with caplog.at_level(logging.WARNING, logger="doge.loader"):
        assert read_again(site, "2026-12-19 05:30") == [missing_day]

    assert any(f"has no entry for Sitting {missing_day}" in m for m in caplog.messages)
