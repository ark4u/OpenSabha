"""Every Member's Questions, as the House average needs them, against a plain count of the same
rule: one Question at a time, each day put to the Offices held on it. Read from every saved answer,
then with the database edited, in a transaction that is undone, into cases the answers do not have."""

from __future__ import annotations

import random
from collections.abc import Iterator
from datetime import date, timedelta

import pytest
from sqlalchemy import Connection, Engine, text

from doge.api import _question_figures
from doge.offices import MinisterLevel, OfficeKind
from doge.record import (
    QUESTIONS_NOT_WHILE,
    HeldOffice,
    Questions,
    QuestionsMeasured,
    held_offices,
    measure_over,
    questions_measured_over,
)
from tests.conftest import empty_database, recorded

MANI_A = 5814  # sat throughout, holds no Office
NAVASKANI_K = 4962  # likewise, and asked a joint Question with Mani A, answered 4 Aug 2026
RAHUL_GANDHI = 4074  # Leader of the Opposition, who asks Questions


def plain_measured(answered: list[date], sittings: set[date], offices: list[HeldOffice]) -> QuestionsMeasured:
    at_sittings = measure_over(set(answered) & sittings, offices, QUESTIONS_NOT_WHILE)
    all_days = measure_over(answered, offices, QUESTIONS_NOT_WHILE)
    return QuestionsMeasured(at_sittings.sittings, at_sittings.not_applicable, frozenset(all_days.sittings))


def plain_figures(connection: Connection) -> dict[int, tuple[Questions, QuestionsMeasured]]:
    answered = list(connection.execute(text("SELECT DISTINCT answer_date FROM question WHERE lok_sabha = 18")).scalars())
    sittings = set(connection.execute(text("SELECT date FROM sitting WHERE lok_sabha = 18")).scalars())
    asked: dict[int, list[tuple[date, str]]] = {}
    for member_id, day, kind in connection.execute(
        text(
            "SELECT member_id, answer_date, type FROM question_asker JOIN question ON id = question_id"
            " WHERE lok_sabha = 18"
        )
    ):
        asked.setdefault(member_id, []).append((day, kind))
    offices = held_offices(connection)
    figures = {}
    for member_id, mpsno, first, last in connection.execute(
        text(
            "SELECT m.id, m.mpsno, min(a.date), max(a.date) FROM attendance a JOIN member m ON m.id = a.member_id"
            " WHERE m.lok_sabha = 18 GROUP BY m.id"
        )
    ):
        measured = plain_measured([d for d in answered if first <= d <= last], sittings, offices.get(mpsno, []))
        kinds = [kind for day, kind in asked.get(member_id, []) if day in measured.days]
        counted = Questions(kinds.count("STARRED"), kinds.count("UNSTARRED"), len(measured.sittings))
        figures[member_id] = (counted, measured)
    return figures


def check(connection: Connection) -> dict[int, tuple[Questions, QuestionsMeasured]]:
    """The figures by Member number, once they are the same as the plain count's."""
    figures = {
        member_id: (f.questions, f.measured)
        for member_id, f in _question_figures(connection, held_offices(connection)).items()
    }
    assert figures == plain_figures(connection)
    numbers = {row.id: row.mpsno for row in connection.execute(text("SELECT id, mpsno FROM member"))}
    return {numbers[member_id]: figure for member_id, figure in figures.items()}


@pytest.fixture(scope="module")
def everything(database_url: str) -> Iterator[Engine]:
    engine = empty_database(database_url)
    recorded(engine, questions=True)
    yield engine
    engine.dispose()


@pytest.fixture
def connection(everything: Engine) -> Iterator[Connection]:
    """Every saved answer, to be edited by one test: nothing it writes is kept."""
    with everything.connect() as connection:
        yield connection
        connection.rollback()


def give_office(connection: Connection, mpsno: int, kind: OfficeKind, first: str, last: str | None) -> None:
    connection.execute(
        text(
            "INSERT INTO office (person_id, kind, level, first_date, last_date, source_url, fetched_at)"
            " SELECT id, :kind, :level, CAST(:first AS date), CAST(:last AS date), 'https://sansad.in/', now()"
            " FROM person WHERE mpsno = :mpsno"
        ),
        {
            "mpsno": mpsno,
            "kind": kind,
            "level": MinisterLevel.MINISTER_OF_STATE if kind is OfficeKind.MINISTER else None,
            "first": first,
            "last": last,
        },
    )


def test_every_member_of_the_saved_answers(connection: Connection) -> None:
    figures = check(connection)

    assert len(figures) == 545
    assert figures[MANI_A][0].asked > 0
    # The Leader of the Opposition asks Questions, and is measured over his whole time.
    assert figures[RAHUL_GANDHI][1].applies
    assert not figures[RAHUL_GANDHI][1].not_applicable


def test_nothing_loaded(connection: Connection) -> None:
    connection.execute(text("TRUNCATE person, member, office, sitting, attendance, question, question_asker CASCADE"))

    assert check(connection) == {}


@pytest.mark.parametrize("emptied", ["question", "question_asker", "sitting", "attendance", "office"])
def test_one_step_not_loaded_yet(connection: Connection, emptied: str) -> None:
    connection.execute(text(f"DELETE FROM {emptied}"))

    figures = check(connection)

    assert len(figures) == (0 if emptied == "attendance" else 545)


def test_questions_asked_before_and_after_an_office_count(connection: Connection) -> None:
    before = check(connection)[MANI_A][0]
    give_office(connection, MANI_A, OfficeKind.MINISTER, "2025-02-01", "2025-08-10")
    # Overlaps the first, so days under both are put down to the one held first.
    give_office(connection, MANI_A, OfficeKind.SPEAKER, "2025-07-25", "2025-12-10")
    give_office(connection, MANI_A, OfficeKind.MINISTER, "2026-07-01", None)

    figures = check(connection)

    counted, measured = figures[MANI_A]
    assert 0 < counted.asked < before.asked
    assert [n.office.kind for n in measured.not_applicable] == [
        OfficeKind.MINISTER, OfficeKind.SPEAKER, OfficeKind.MINISTER
    ]  # fmt: skip
    # A joint Question no longer counts for the asker who holds an Office, and still does for the other.
    assert date(2026, 8, 4) not in measured.days
    assert date(2026, 8, 4) in figures[NAVASKANI_K][1].days


def test_an_office_whose_holder_asks_questions_changes_nothing(connection: Connection) -> None:
    before = check(connection)[MANI_A]
    give_office(connection, MANI_A, OfficeKind.LEADER_OF_THE_OPPOSITION, "2025-02-01", None)
    give_office(connection, MANI_A, OfficeKind.DEPUTY_SPEAKER, "2024-07-01", "2025-01-31")

    assert check(connection)[MANI_A] == before


@pytest.mark.parametrize(
    "outside",
    ["date < '2025-02-01'", "date > '2025-12-01'", "date NOT BETWEEN '2025-02-01' AND '2025-12-01'"],
)
def test_questions_answered_outside_a_member_s_time_do_not_count(connection: Connection, outside: str) -> None:
    before = check(connection)[MANI_A][0]
    connection.execute(
        text(f"DELETE FROM attendance WHERE {outside} AND member_id = (SELECT id FROM member WHERE mpsno = :mpsno)"),
        {"mpsno": MANI_A},
    )

    counted = check(connection)[MANI_A][0]

    assert 0 < counted.asked < before.asked
    assert 0 < counted.sittings < before.sittings


def test_a_member_in_no_attendance_list_has_no_figure(connection: Connection) -> None:
    connection.execute(
        text("DELETE FROM attendance WHERE member_id = (SELECT id FROM member WHERE mpsno = :mpsno)"), {"mpsno": MANI_A}
    )

    assert MANI_A not in check(connection)


def test_five_houses_of_questions_and_a_member_named_on_thousands(connection: Connection) -> None:
    """680 Sittings with Questions and 280,000 names, one Member's on 20,000 more."""
    # Copies of rows already checked: skip the foreign keys, most of the time this takes.
    connection.execute(text("SET LOCAL session_replication_role = replica"))
    connection.execute(
        text("INSERT INTO sitting SELECT 18, date + n * 1000, session + n * 10 FROM sitting, generate_series(1, 4) n")
    )
    connection.execute(
        text("INSERT INTO attendance SELECT member_id, date + n * 1000, code FROM attendance, generate_series(1, 4) n")
    )
    connection.execute(
        text(
            "INSERT INTO question (lok_sabha, session, type, number, slug, answer_date, subject, ministry_as_given,"
            " askers_as_given, fetched_at) SELECT lok_sabha, session + n * 10, type, number, slug || '-' || n,"
            " answer_date + n * 1000, subject, ministry_as_given, askers_as_given, fetched_at"
            " FROM question, generate_series(1, 4) n"
        )
    )
    connection.execute(
        text(
            "INSERT INTO question_asker SELECT copy.id, a.member_id FROM question_asker a"
            " JOIN question q ON q.id = a.question_id JOIN generate_series(1, 4) n ON true"
            " JOIN question copy ON copy.slug = q.slug || '-' || n"
        )
    )
    connection.execute(
        text(
            "INSERT INTO question_asker SELECT q.id, m.id FROM (SELECT id FROM question ORDER BY id LIMIT 20000) q,"
            " member m WHERE m.mpsno = :mpsno ON CONFLICT DO NOTHING"
        ),
        {"mpsno": MANI_A},
    )
    # Counted by Postgres first, and then day by day.
    whole, _ = check(connection)[MANI_A]
    give_office(connection, MANI_A, OfficeKind.MINISTER, "2025-02-01", "2030-01-01")
    part, _ = check(connection)[MANI_A]

    assert whole.asked > 20_000
    assert whole.sittings == 5 * 136
    assert 0 < part.asked < whole.asked


def test_any_offices_split_the_days_as_one_day_at_a_time_does() -> None:
    chance = random.Random(18)
    start = date(2024, 6, 24)
    for _ in range(500):
        days = [start + timedelta(chance.randrange(60)) for _ in range(chance.randrange(40))]
        sittings = {day for day in days if chance.random() < 0.8} | {start + timedelta(chance.randrange(60))}
        offices = []
        for _ in range(chance.randrange(5)):
            kind = chance.choice(list(OfficeKind))
            first = start + timedelta(chance.randrange(-10, 60))
            last = chance.choice([None, first + timedelta(chance.randrange(30))])
            offices.append(HeldOffice(kind, MinisterLevel.MINISTER_OF_STATE if kind == "minister" else None, first, last))

        assert questions_measured_over(days, sittings, offices) == plain_measured(days, sittings, offices)
