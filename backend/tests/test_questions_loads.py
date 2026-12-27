"""Loading Questions: how askers are matched, how a list in pages is read, and how
disagreements between the Members' lists, the names a Question prints, the Sittings and
the Offices are reported, never corrected, and which lists each run reads. Each test loads
every other saved answer of 18 Dec 2026, then Members' lists of Questions made up from the
saved ones of 19 Dec 2026: two Members' real lists, edited in the test, and an empty list
for every other Member."""

from __future__ import annotations

import copy
import gzip
import json
import logging
from datetime import date
from functools import cache
from typing import Any

import psycopg
import pytest
from sqlalchemy import Engine, insert, select, text

from doge.db import member, person, question, question_asker, raw_response, record_source
from doge.loader import (
    _question_name_index,
    _resolve_question_askers,
    load_questions,
)
from doge.loader import main as loader_main
from doge.sansad import FetchFailed, QuestionType, SavedResponse, ShapeChanged, _parse_question
from tests.conftest import FETCHED, FIXTURES, QUESTIONS, Site, at, recorded

MANI_A, NAVASKANI_K, RAJNATH = 5814, 4962, 4268
DHARMAPURI = "/members/5814-dharmapuri-tamil-nadu"  # Mani A
JOINT = "/questions/8-unstarred-2643"  # asked by Mani A and Navaskani K


@cache
def _saved_lists() -> dict[int, list[dict[str, Any]]]:
    data = json.loads(gzip.decompress((FIXTURES / QUESTIONS).read_bytes()))
    return {
        int(r["url"].split("memberCode=")[1].split("&")[0]): r["body"][0]["listOfQuestions"]
        for r in data
        if any(f"memberCode={mpsno}&" in r["url"] for mpsno in (MANI_A, NAVASKANI_K))
    }


def saved_list(mpsno: int) -> list[dict[str, Any]]:
    """A fresh copy of a Member's saved list of Questions, safe to edit."""
    return copy.deepcopy(_saved_lists()[mpsno])


def entry(listed: list[dict[str, Any]], session: int, number: int, kind: str = "UNSTARRED") -> dict[str, Any]:
    return next(q for q in listed if (q["sessionNo"], q["quesNo"], q["type"]) == (str(session), number, kind))


def answer(
    mpsno: int, listed: list[dict[str, Any]], total: int | None = None, page: int = 1, session: int | None = None
) -> SavedResponse:
    """One page of a Member's list of Questions, or of their list of one Session, counting
    `total` Questions in all."""
    url = (
        "https://sansad.in/api_ls/question/qetFilteredQuestionsAns?loksabhaNo=18"
        f"{f'&sessionNumber={session}' if session else ''}&memberCode={mpsno}&pageNo={page}&pageSize=1000&locale=en"
    )
    return SavedResponse(url, FETCHED.now(), 200, [{"listOfQuestions": listed, "totalRecordSize": total or len(listed)}])


def load(engine: Engine, site: Site, *answers: SavedResponse, clock: str = "2026-12-18 10:17") -> int:
    """Loads Questions in per-Member mode from `answers`, and an empty list, whole and
    of Session 9, for every other Member."""
    with engine.connect() as connection:
        everyone = connection.execute(select(member.c.mpsno).distinct()).scalars().all()
    empty = [answer(mpsno, [], session=session) for mpsno in everyone for session in (None, 9)]
    site.transport.saved = [*answers, *empty, *site.transport.saved]
    return load_questions(engine, site.client(at(clock)), per_member=True)


def date_answer(
    session: int, day: date, listed: list[dict[str, Any]], total: int | None = None, page: int = 1
) -> SavedResponse:
    """One page of a day's Questions fetched by `answerdate` without `memberCode`."""
    url = (
        "https://sansad.in/api_ls/question/qetFilteredQuestionsAns?loksabhaNo=18"
        f"&sessionNumber={session}&answerdate={day:%d.%m.%Y}&pageNo={page}&pageSize=1000&locale=en"
    )
    return SavedResponse(
        url, FETCHED.now(), 200, [{"listOfQuestions": listed, "totalRecordSize": len(listed) if total is None else total}]
    )


@cache
def _all_saved_questions() -> tuple[dict[tuple[int, QuestionType, int], dict[str, Any]], dict[tuple[int, QuestionType, int], set[int]]]:
    """Every unique Question in the 19 Dec 2026 fixture and its ground-truth `mpsno` set."""
    data = json.loads(gzip.decompress((FIXTURES / QUESTIONS).read_bytes()))
    raw_by_key: dict[tuple[int, QuestionType, int], dict[str, Any]] = {}
    truth: dict[tuple[int, QuestionType, int], set[int]] = {}
    for r in data:
        mpsno = int(r["url"].split("memberCode=")[1].split("&")[0])
        for q in r["body"][0]["listOfQuestions"]:
            key = (int(q["sessionNo"]), QuestionType(q["type"]), int(q["quesNo"]))
            raw_by_key.setdefault(key, q)
            truth.setdefault(key, set()).add(mpsno)
    return raw_by_key, truth


def _seed_prior_full_read(engine: Engine, when: str) -> None:
    with engine.begin() as connection:
        connection.execute(
            insert(record_source),
            [{"record_type": "questions/date-2024-06-24", "url": "https://sansad.in/", "fetched_at": at(when).now()}],
        )


def test_a_joint_question_is_matched_to_each_asker_by_their_number_not_their_name(engine: Engine) -> None:
    site = recorded(engine)
    navaskani = saved_list(NAVASKANI_K)
    # Whatever the name printed, it is the lists that say who asked.
    entry(navaskani, 8, 2643)["member"] = ["Shri Mani A", "Someone Else"]

    load(engine, site, answer(MANI_A, saved_list(MANI_A)), answer(NAVASKANI_K, navaskani))

    page = site.get(JOINT, FETCHED)
    assert [a["name"] for a in page["askers"]] == ["Mani A", "Navaskani K"]
    # The lists were fetched in number order; the first to include a Question gives its text.
    assert page["askers_as_given"] == ["Shri Mani A", "Someone Else"]


def test_a_name_printed_twice_is_one_asker(engine: Engine, caplog: pytest.LogCaptureFixture) -> None:
    site = recorded(engine)
    mani = saved_list(MANI_A)
    entry(mani, 8, 4028)["member"] = ["Shri Mani A", "Shri Mani A"]

    with caplog.at_level(logging.WARNING, logger="doge.loader"):
        load(engine, site, answer(MANI_A, mani))

    assert site.get("/questions/8-unstarred-4028", FETCHED)["askers_as_given"] == ["Shri Mani A"]
    assert "Question 4028 of Session 8 names" not in caplog.text


def test_disagreements_are_reported_and_the_lists_loaded(engine: Engine, caplog: pytest.LogCaptureFixture) -> None:
    site = recorded(engine)
    mani = saved_list(MANI_A)
    # Communications, spelt as Sessions 2 to 5 spell it, and a Ministry renamed in 2020.
    entry(mani, 8, 3792)["ministry"] = "COMMUNICATION"
    entry(mani, 6, 2226)["ministry"] = "HUMAN RESOURCE DEVELOPMENT"
    # Rajnath Singh, a Minister throughout, named on one of Mani A's Questions.
    rajnath = [entry(saved_list(MANI_A), 8, 4028)]

    with caplog.at_level(logging.WARNING, logger="doge.loader"):
        # Navaskani K's list is left empty, so the joint Question is in one list only.
        assert load(engine, site, answer(MANI_A, mani), answer(RAJNATH, rajnath)) == 127

    assert (
        "UNSTARRED Question 2643 of Session 8 names 2 askers (Shri Mani A; Shri Navaskani K), "
        "but 1 Members' lists include it: LS 5814"
    ) in caplog.text
    assert (
        "1 Questions are put to 'COMMUNICATION', taken as a spelling of the Ministry of Communications "
        "(QUESTION_MINISTRY_SPELLINGS)"
    ) in caplog.text
    assert "1 Questions are put to 'HUMAN RESOURCE DEVELOPMENT', which no Office loaded names" in caplog.text
    assert "1 Questions of Session 4 are answered on 2025-03-13, which is not a Sitting by its debates" in caplog.text
    assert "LS 4268 is named on 1 Questions answered while cabinet_minister, 2026-08-12 to 2026-08-12" in caplog.text
    # Loaded as given: the Minister's Question counts nowhere, but is on the Question's page.
    assert [a["name"] for a in site.get("/questions/8-unstarred-4028", FETCHED)["askers"]] == ["Mani A", "Rajnath Singh"]
    assert site.get(DHARMAPURI, FETCHED)["questions"]["asked"] == 127
    assert site.get("/questions/8-unstarred-3792", FETCHED)["ministry"]["slug"] == "communications"
    assert site.get("/questions/6-unstarred-2226", FETCHED)["ministry"] is None


def test_question_and_answer_text_is_never_stored_not_even_in_the_archive(engine: Engine) -> None:
    site = recorded(engine)
    mani = saved_list(MANI_A)
    # Empty in every answer so far, but the fields are there (ADR 0004: linked, never copied).
    entry(mani, 8, 4028).update(questionText="QUESTION-TEXT", answerText="ANSWER-TEXT", extra="NEW-FIELD")

    load(engine, site, answer(MANI_A, mani))

    with engine.connect() as connection:
        archived = b"".join(connection.execute(select(raw_response.c.body)).scalars())
    assert b"QUESTION-TEXT" not in archived and b"ANSWER-TEXT" not in archived and b"NEW-FIELD" not in archived
    assert b"Improve Digital and Telecom Connectivity" in archived


def test_a_list_in_pages_is_read_to_its_end(engine: Engine) -> None:
    site = recorded(engine)
    mani = saved_list(MANI_A)

    load(engine, site, answer(MANI_A, mani[:100], total=127), answer(MANI_A, mani[100:], total=127, page=2))

    assert site.get(DHARMAPURI, FETCHED)["questions"]["asked"] == 127


def test_an_answer_that_cannot_be_trusted_fails_loudly_and_keeps_the_questions_loaded(engine: Engine) -> None:
    site = recorded(engine)
    load(engine, site, answer(MANI_A, saved_list(MANI_A)))
    before = site.get(DHARMAPURI, FETCHED)

    # Read again after Session 9 ends on 30 Dec 2026.
    later = saved_list(MANI_A)
    entry(later, 8, 4028)["lokNo"] = "17"
    with pytest.raises(ShapeChanged, match="UNSTARRED Question 4028 is from Lok Sabha '17'"):
        load(engine, site, answer(MANI_A, later), clock="2026-12-31 06:00")
    # A list that counts more Questions than its pages give.
    with pytest.raises(FetchFailed, match="pageNo=2"):
        load(engine, site, answer(MANI_A, saved_list(MANI_A), total=128), clock="2026-12-31 06:00")
    # A list of the Session underway that gives another Session's Questions.
    with pytest.raises(ShapeChanged, match="the list for Session 9 gives a Question of Session 8"):
        load(engine, site, answer(MANI_A, saved_list(MANI_A), session=9), clock="2026-12-22 06:00")

    assert site.get(DHARMAPURI, FETCHED) == before


def test_a_write_that_fails_part_way_keeps_the_questions_loaded(engine: Engine) -> None:
    site = recorded(engine)
    load(engine, site, answer(MANI_A, saved_list(MANI_A)))
    before = site.get(DHARMAPURI, FETCHED), site.get(JOINT, FETCHED)
    # The database refuses the askers, once the old Questions are deleted and the new ones added.
    with engine.begin() as connection:
        connection.execute(text("ALTER TABLE question_asker ADD CONSTRAINT refused CHECK (member_id < 0) NOT VALID"))

    with pytest.raises(psycopg.errors.CheckViolation, match="refused"):
        load(engine, site, answer(MANI_A, saved_list(MANI_A)[:100]), clock="2026-12-31 06:00")

    assert (site.get(DHARMAPURI, FETCHED), site.get(JOINT, FETCHED)) == before


def test_text_is_stored_as_given_whatever_it_contains(engine: Engine) -> None:
    site = recorded(engine)
    mani = saved_list(MANI_A)
    # What COPY and Postgres's arrays write in their own way: \N is a null, and so is NULL.
    subject, askers = r'\N back\slash \t "quoted" {braces}, खुली सभा', ['Shri "A", {B}', "NULL", r"\N"]
    entry(mani, 8, 4028).update(subjects=subject, member=askers)

    load(engine, site, answer(MANI_A, mani))

    with engine.connect() as connection:
        stored = connection.execute(
            select(question.c.subject, question.c.askers_as_given).where(question.c.slug == "8-unstarred-4028")
        ).one()
    assert tuple(stored) == (subject, askers)


def test_later_runs_read_the_session_underway_and_every_whole_list_once_after_it_ends(
    engine: Engine, caplog: pytest.LogCaptureFixture
) -> None:
    site = recorded(engine)
    load(engine, site, answer(MANI_A, saved_list(MANI_A)))
    # Session 9 sits from 21 to 30 Dec 2026. A first answer of it, made up from an earlier.
    first = entry(saved_list(MANI_A), 8, 4028) | {"sessionNo": "9", "quesNo": 101, "date": "21.12.2026"}

    with caplog.at_level(logging.INFO, logger="doge.loader"):
        # Between Sessions, with every whole list read after the last one ended.
        assert load(engine, site, clock="2026-12-19 06:00") == 0
        assert "nothing to read" in caplog.text
        # In a Session, only its lists are read, and only its Questions replaced.
        assert load(engine, site, answer(MANI_A, [first], session=9), clock="2026-12-21 20:00") == 1
        assert "Reading only Session 9's Questions, as it is underway" in caplog.text
        assert [a["name"] for a in site.get("/questions/9-unstarred-101", FETCHED)["askers"]] == ["Mani A"]
        assert site.get(JOINT, FETCHED)["askers"][0]["name"] == "Mani A"
        # After it ends, every whole list once more, which replaces every Question.
        assert load(engine, site, answer(MANI_A, saved_list(MANI_A)), clock="2026-12-31 06:00") == 127
        assert "Session 9 has ended since they were read on 2026-12-18" in caplog.text
        site.get("/questions/9-unstarred-101", FETCHED, status=404)
        caplog.clear()
        assert load(engine, site, clock="2027-01-01 06:00") == 0
        assert "nothing to read" in caplog.text


def test_questions_on_date_paginates_and_validates_session_and_date(engine: Engine) -> None:
    site = recorded(engine)
    raw_by_key, _ = _all_saved_questions()
    aug_12 = [q for q in raw_by_key.values() if q["sessionNo"] == "8" and q["date"] == "12.08.2026"]
    assert len(aug_12) == 250
    day = date(2026, 8, 12)

    site.transport.saved = [
        date_answer(8, day, aug_12[:150], total=250, page=1),
        date_answer(8, day, aug_12[150:], total=250, page=2),
    ]
    fetched = site.client(FETCHED).questions_on_date(8, day)
    assert len(fetched.value) == 250
    assert "answerdate=12.08.2026" in fetched.url
    assert "memberCode=" not in fetched.url

    wrong_session = [copy.deepcopy(aug_12[0]) | {"sessionNo": "7"}]
    site.transport.saved = [date_answer(8, day, wrong_session)]
    with pytest.raises(ShapeChanged, match="the list for Session 8 gives a Question of Session 7"):
        site.client(FETCHED).questions_on_date(8, day)

    wrong_date = [copy.deepcopy(aug_12[0]) | {"date": "11.08.2026"}]
    site.transport.saved = [date_answer(8, day, wrong_date)]
    with pytest.raises(ShapeChanged, match="gives a Question answered on 2026-08-11"):
        site.client(FETCHED).questions_on_date(8, day)


def test_answerdate_mode_matches_all_250_questions_on_12_aug_2026(engine: Engine) -> None:
    site = recorded(engine)
    _seed_prior_full_read(engine, "2026-07-19 06:00")
    raw_by_key, truth = _all_saved_questions()
    aug_12 = [q for q in raw_by_key.values() if q["sessionNo"] == "8" and q["date"] == "12.08.2026"]
    expected = {k: truth[k] for k, q in raw_by_key.items() if q["sessionNo"] == "8" and q["date"] == "12.08.2026"}
    assert len(expected) == 250

    requested: list[str] = []
    original_get = site.transport.get

    def tracking_get(url: str) -> Any:
        requested.append(url)
        return original_get(url)

    site.transport.get = tracking_get  # type: ignore[method-assign]
    weekdays = [date(2026, 7, d) for d in range(20, 32)] + [date(2026, 8, d) for d in range(1, 13)]
    site.transport.saved = [
        date_answer(8, d, aug_12 if d == date(2026, 8, 12) else [])
        for d in weekdays
        if d.weekday() < 5
    ]

    loaded = load_questions(engine, site.client(at("2026-08-12 20:00")))
    assert loaded == 250
    assert all("answerdate=" in url and "memberCode=" not in url for url in requested)
    assert len(requested) == 18

    with engine.connect() as connection:
        rows = connection.execute(
            select(question.c.session, question.c.type, question.c.number, member.c.mpsno)
            .join(question_asker, question_asker.c.question_id == question.c.id)
            .join(member, member.c.id == question_asker.c.member_id)
        ).all()
        sources = connection.execute(select(record_source.c.record_type)).scalars().all()

    actual: dict[tuple[int, QuestionType, int], set[int]] = {}
    for sess, kind, number, mpsno in rows:
        actual.setdefault((sess, QuestionType(kind), number), set()).add(mpsno)
    assert actual == expected
    assert any(s == "questions/session-8/date-2026-08-12" for s in sources)


def test_full_fixture_name_resolution_matches_34716_of_34720_and_flags_only_4_empty_rows(engine: Engine) -> None:
    recorded(engine)
    with engine.connect() as connection:
        members = connection.execute(
            select(member.c.mpsno, person.c.name)
            .join(person, person.c.mpsno == member.c.mpsno)
            .where(member.c.lok_sabha == 18)
        ).all()
    index = _question_name_index(members)
    raw_by_key, truth = _all_saved_questions()
    parsed = {key: _parse_question("fixture", raw) for key, raw in raw_by_key.items()}

    exact = 0
    empty: list[tuple[int, QuestionType, int]] = []
    other_failures: list[tuple[tuple[int, QuestionType, int], str]] = []
    for key, q in sorted(parsed.items()):
        resolved, reason = _resolve_question_askers([q], index)
        if resolved is None:
            assert reason is not None
            if "lists no askers (member=[])" in reason:
                empty.append(key)
            else:
                other_failures.append((key, reason))
        else:
            assert resolved[key] == truth[key], f"Mismatch for {key}: {resolved[key]} != {truth[key]}"
            exact += 1

    assert len(parsed) == 34720
    assert exact == 34716
    assert other_failures == []
    assert empty == [
        (4, QuestionType.UNSTARRED, 2482),
        (4, QuestionType.UNSTARRED, 2511),
        (4, QuestionType.UNSTARRED, 2524),
        (4, QuestionType.UNSTARRED, 2525),
    ]
    # Sessions 2, 3, 5, 6, 7, 8 all resolve 100% cleanly without fallback.
    for sess in (2, 3, 5, 6, 7, 8):
        sess_questions = [q for q in parsed.values() if q.session == sess]
        resolved, reason = _resolve_question_askers(sess_questions, index)
        assert reason is None and resolved is not None


def test_answerdate_mode_session_day_makes_one_request_instead_of_545(engine: Engine) -> None:
    site = recorded(engine)
    _seed_prior_full_read(engine, "2026-12-18 09:00")
    first = entry(saved_list(MANI_A), 8, 4028) | {"sessionNo": "9", "quesNo": 101, "date": "21.12.2026"}
    requested: list[str] = []
    original_get = site.transport.get

    def tracking_get(url: str) -> Any:
        requested.append(url)
        return original_get(url)

    site.transport.get = tracking_get  # type: ignore[method-assign]
    site.transport.saved = [date_answer(9, date(2026, 12, 21), [first])]

    assert load_questions(engine, site.client(at("2026-12-21 20:00"))) == 1
    assert len(requested) == 1
    assert "answerdate=21.12.2026" in requested[0]
    assert "memberCode=" not in requested[0]
    assert [a["name"] for a in site.get("/questions/9-unstarred-101", FETCHED)["askers"]] == ["Mani A"]


@pytest.mark.parametrize(
    ("bad_askers", "expected_log"),
    [
        ([], "lists no askers (member=[])"),
        (["Shri Nobody Here"], "names unresolved asker 'Shri Nobody Here'"),
    ],
)
def test_answerdate_mode_falls_back_to_per_member_on_empty_or_unresolved_name(
    engine: Engine, caplog: pytest.LogCaptureFixture, bad_askers: list[str], expected_log: str
) -> None:
    site = recorded(engine)
    _seed_prior_full_read(engine, "2026-12-18 09:00")
    q_date = entry(saved_list(MANI_A), 8, 4028) | {
        "sessionNo": "9",
        "quesNo": 101,
        "date": "21.12.2026",
        "member": bad_askers,
    }
    with engine.connect() as connection:
        everyone = connection.execute(select(member.c.mpsno).distinct()).scalars().all()
    site.transport.saved = [
        date_answer(9, date(2026, 12, 21), [q_date]),
        answer(MANI_A, [q_date], session=9),
        *(answer(mpsno, [], session=9) for mpsno in everyone if mpsno != MANI_A),
    ]

    with caplog.at_level(logging.WARNING, logger="doge.loader"):
        assert load_questions(engine, site.client(at("2026-12-21 20:00"))) == 1

    assert "Falling back to per-Member question fetch for Session 9" in caplog.text
    assert expected_log in caplog.text
    assert [a["name"] for a in site.get("/questions/9-unstarred-101", FETCHED)["askers"]] == ["Mani A"]


def test_answerdate_mode_falls_back_on_ambiguous_name_without_guessing(
    engine: Engine, caplog: pytest.LogCaptureFixture
) -> None:
    site = recorded(engine)
    _seed_prior_full_read(engine, "2026-12-18 09:00")
    # Verify ambiguity directly in the resolver and end-to-end via load_questions.
    sample = _parse_question(
        "fixture",
        entry(saved_list(MANI_A), 8, 4028) | {"sessionNo": "9", "quesNo": 101, "date": "21.12.2026"},
    )
    resolved, reason = _resolve_question_askers([sample], _question_name_index([(5814, "Mani A"), (9999, "Shri A Mani")]))
    assert resolved is None
    assert reason is not None and "ambiguous asker" in reason and "5814, 9999" in reason

    # Now add a second 18th LS Member with the same normalized name in Postgres.
    with engine.begin() as connection:
        connection.execute(insert(person), [{"mpsno": 9999, "name": "Mani A"}])
        const_id = connection.execute(select(member.c.constituency_id).where(member.c.mpsno == MANI_A)).scalar_one()
        connection.execute(
            insert(member),
            [
                {
                    "lok_sabha": 18,
                    "mpsno": 9999,
                    "constituency_id": const_id,
                    "slug": "9999-duplicate",
                    "sitting": True,
                    "listed_at": FETCHED.now(),
                }
            ],
        )
        everyone = connection.execute(select(member.c.mpsno).distinct()).scalars().all()
    q_date = entry(saved_list(MANI_A), 8, 4028) | {"sessionNo": "9", "quesNo": 101, "date": "21.12.2026"}
    site.transport.saved = [
        date_answer(9, date(2026, 12, 21), [q_date]),
        answer(MANI_A, [q_date], session=9),
        *(answer(mpsno, [], session=9) for mpsno in everyone if mpsno != MANI_A),
    ]

    with caplog.at_level(logging.WARNING, logger="doge.loader"):
        assert load_questions(engine, site.client(at("2026-12-21 20:00"))) == 1

    assert "Falling back to per-Member question fetch for Session 9" in caplog.text
    assert "ambiguous asker" in caplog.text
    assert [a["name"] for a in site.get("/questions/9-unstarred-101", FETCHED)["askers"]] == ["Mani A"]


def test_cli_per_member_questions_flag(monkeypatch: pytest.MonkeyPatch, engine: Engine) -> None:
    recorded_calls: list[bool] = []

    def fake_load_questions(_engine: Engine, _client: Any, *, per_member: bool = False) -> int:
        recorded_calls.append(per_member)
        return 0

    monkeypatch.setenv("DATABASE_URL", str(engine.url))
    monkeypatch.setattr("doge.loader.load_questions", fake_load_questions)
    monkeypatch.setattr("doge.loader.STEPS", {"questions": (fake_load_questions, "Questions")})

    loader_main(["questions"])
    loader_main(["questions", "--per-member-questions"])

    assert recorded_calls == [False, True]
