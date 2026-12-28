"""The read API: JSON shaped for each page. It is the only part of DOGE that reads the
database for the web app (ADR 0005), and it takes "now" from an injected clock."""

from __future__ import annotations

import datetime as dt
import hashlib
import re
import threading
from collections import Counter
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from itertools import pairwise
from typing import Annotated, Any

from fastapi import FastAPI, Header, HTTPException, Response
from fastapi.middleware.gzip import GZipMiddleware
from pydantic import BaseModel
from sqlalchemy import (
    ARRAY,
    ColumnElement,
    Connection,
    Date,
    Engine,
    FromClause,
    Integer,
    Select,
    Text,
    and_,
    any_,
    bindparam,
    case,
    cast,
    exists,
    func,
    literal,
    or_,
    select,
    true,
)
from sqlalchemy.dialects.postgresql import distinct_on

from doge import LOK_SABHA
from doge.bills import Stage, text_as_introduced
from doge.clock import IST, Clock, today
from doge.db import (
    ATTENDANCE_SOURCES,
    BILLS,
    LIVE_VIDEO,
    MEMBERS,
    MINISTERS,
    QUESTIONS_SOURCES,
    SITTING_DAYS,
    VACANT_CONSTITUENCIES,
    attendance,
    attendance_source,
    bill,
    bill_document,
    bill_text,
    constituency,
    day_paper,
    day_papers_source,
    debate_dates_source,
    live_video,
    member,
    ministry,
    office,
    office_ministry,
    party,
    party_snapshot,
    person,
    photo,
    question,
    question_asker,
    questions_source,
    record_source,
    sitting,
    sitting_day,
    sitting_period,
    uncorrected_debates_source,
)
from doge.offices import MinisterLevel, OfficeKind
from doge.record import (
    QUESTIONS_NOT_WHILE,
    Attendance,
    HeldOffice,
    PerSitting,
    Questions,
    QuestionsMeasured,
    count_attendance,
    count_questions,
    held_offices,
    house_average,
    not_required_while,
    questions_house_average,
    questions_measured_over,
)
from doge.sansad import (
    FULL_DAY,
    LOK_SABHA_HOME,
    SANSAD,
    AttendanceCode,
    BillDocument,
    BillKind,
    BillStatus,
    House,
    PaperKind,
    QuestionType,
    debate_hour,
    in_sitting_order,
    profile_url,
)
from doge.search import Searchable, search
from doge.slugs import slugify
from doge.today import DayState, classify, read_calendar

CREDIT = "Lok Sabha Secretariat"
RAJYA_SABHA_CREDIT = "Rajya Sabha Secretariat"
# sansad.in's own pages for what the Member list and the Council of Ministers list say,
# for citizens to check: the API answers behind them also carry personal details, so
# we do not link to those.
MEMBERS_PAGE = "https://sansad.in/ls/members"
COUNCIL_PAGE = "https://sansad.in/ls/members/in-council-of-ministers"
# sansad.in's own page for each Session's debates, where citizens can read the debates of
# each day the House sat: the answer the loader reads lists only their dates.
DEBATES_PAGE = "https://sansad.in/ls/debates/uncorrected"
# sansad.in's own page for Members' attendance, where citizens can look up any Sitting or
# Member: a Member's figure is counted from many days' lists, so it links here.
ATTENDANCE_PAGE = "https://sansad.in/ls/members/attendance"
# sansad.in's own page for Questions and answers, where citizens can search them by Member,
# Ministry, date or number: Questions are read from many Members' lists, so they link here.
QUESTIONS_PAGE = "https://sansad.in/ls/questions/questions-and-answers"

# sansad.in's own pages for each House's Bills, where citizens can check what the Bills
# list says: the list the loader reads is the JSON behind them.
BILLS_PAGES = {
    House.LOK_SABHA: "https://sansad.in/ls/legislation/bills",
    House.RAJYA_SABHA: "https://sansad.in/rs/legislation/bills",
}

# Ministers' levels, most senior first.
SENIORITY = list(MinisterLevel)


class Source(BaseModel):
    credit: str
    url: str
    fetched_at: dt.datetime


class SittingPeriod(BaseModel):
    number: int
    first_date: dt.date
    last_date: dt.date


class SessionSummary(BaseModel):
    session: int
    sitting_periods: list[SittingPeriod]
    # How many Sittings its debates show, and how many Sitting days are still to come or
    # too recent for their debates to have been released.
    sittings: int
    scheduled: int


class Sessions(BaseModel):
    # Newest first.
    sessions: list[SessionSummary]
    # The calendar, and each Session's debate dates (as of the earliest fetched).
    source: Source | None
    debates_source: Source | None


class SittingPeriodDays(SittingPeriod):
    sittings: list[dt.date]
    scheduled: list[dt.date]


class SittingAttendanceEntry(BaseModel):
    slug: str
    name: str
    constituency: str
    code: AttendanceCode


class SittingAttendance(BaseModel):
    # How many Members the day's list counts as signing the register (S, S*, S# and
    # NS@), as not signing (NS) and as not required to sign (NR).
    signed: int
    not_signed: int
    not_required: int
    # Every Member in the day's attendance list, in the order of the register's legend
    # (S, S*, S#, NS, NS@, NR) and then by name.
    entries: list[SittingAttendanceEntry]
    # The day's attendance list.
    source: Source


class Sitting(BaseModel):
    date: dt.date
    session: int
    sitting_period: SittingPeriod | None
    # The calendar, which places it in its Session, and its Session's debate dates, which
    # show the House sat that day.
    source: Source | None
    debates_source: Source | None
    # The Bills introduced in or passed by the Lok Sabha that day.
    bills: list[BillMoved]
    # The Bills list of each House whose Bills are listed, as fetched; none until the
    # Bills are loaded.
    bills_sources: list[Source]
    # None until the day's attendance list is loaded, or while it is not published.
    attendance: SittingAttendance | None
    # None until Questions are loaded.
    questions: SittingQuestions | None
    # The day's official papers and uncorrected debates, as collected while it was watched.
    papers: DayPapers


class Recess(BaseModel):
    after_sitting_period: int
    first_date: dt.date
    last_date: dt.date


class Published(BaseModel):
    """A file the Secretariat published, linked rather than copied (ADR 0004): when DOGE
    first saw it listed, and when it last saw another file put in its place."""

    url: str
    # None for a paper found late, on the first read of its day after the day (a
    # back-fill): when it came out is not known.
    first_seen_at: dt.datetime | None
    replaced_at: dt.datetime | None


class Paper(Published):
    kind: PaperKind
    # A supplementary List of Business's number; for a second or later file listed as the
    # day's List of Business or revised list, its place (2, 3, ...); else None.
    number: int | None


class DebateHour(Published):
    """An hour's uncorrected debate, by the hour it covers (IST)."""

    starts: dt.time
    ends: dt.time


class DayPapers(BaseModel):
    date: dt.date
    # The Lists of Business (the list, the revised list, then the supplementary lists) and
    # the Bulletins Part I and II, as far as they are published.
    papers: list[Paper]
    # Of the papers every Sitting day has (the List of Business and the Bulletins Part I
    # and II), those not seen yet.
    waiting: list[PaperKind]
    # The hourly uncorrected debates published so far, in order, and the full day's.
    uncorrected_debates: list[DebateHour]
    uncorrected_full_day: Published | None
    # The day's calendar of papers and its list of uncorrected debates, as last fetched:
    # None until they are first read.
    source: Source | None
    uncorrected_debates_source: Source | None
    # sansad.in's own page whose calendar lists each day's papers, for a day not read here.
    papers_page: str


class LiveVideo(BaseModel):
    """The Lok Sabha's live video (Sansad TV 1), at the address sansad.in's settings give."""

    url: str
    # The Lok Sabha's home page, whose settings give the address.
    source: Source


class SittingDayNumber(BaseModel):
    # The day's place among its Session's Sitting days, and how many those are.
    number: int
    of: int


class NextSitting(BaseModel):
    date: dt.date
    session: int
    days_away: int
    # What is published for it so far.
    papers: DayPapers


class NextSession(BaseModel):
    session: int
    first_date: dt.date
    last_date: dt.date


class Today(BaseModel):
    date: dt.date
    # One of four, from the calendar and the Session data: never whether the House is
    # sitting at this moment, which the calendar cannot tell.
    state: DayState
    # The Session the day falls in; None outside any Session.
    session: int | None
    # The Sitting period the day falls in, on a Sitting day or a day within it without one.
    sitting_period: SittingPeriod | None
    recess: Recess | None
    # On a Sitting day: its place in its Session, its papers and uncorrected debates so
    # far, and the live video.
    sitting_day: SittingDayNumber | None
    papers: DayPapers | None
    live_video: LiveVideo | None
    # The first Sitting day after today, with what is published for it so far.
    next_sitting: NextSitting | None
    # Outside any Session: the next Session, once its Sitting days are announced.
    next_session: NextSession | None
    # The calendar.
    source: Source | None


class Session(BaseModel):
    session: int
    # From the first day of its first Sitting period to the last day of its last.
    first_date: dt.date
    last_date: dt.date
    sitting_periods: list[SittingPeriodDays]
    # The gaps between consecutive Sitting periods, in order.
    recesses: list[Recess]
    # Sitting days on which the House did not sit, by its debates.
    not_held: list[dt.date]
    # The calendar, and the Session's debate dates.
    source: Source | None
    debates_source: Source | None
    # None until Questions are loaded.
    questions: SessionQuestions | None
    # The Bills the Lok Sabha passed during the Session, in the order it passed them.
    bills_passed: list[BillBrief]
    # The Bills list of each House whose Bills are listed, as fetched; none until the
    # Bills are loaded.
    bills_sources: list[Source]


class Party(BaseModel):
    name: str
    short_name: str


class MemberBrief(BaseModel):
    slug: str
    name: str
    party: Party


class Constituency(BaseModel):
    name: str
    state: str
    state_slug: str
    # The Constituency's page: /constituencies/{slug}.
    slug: str


class ConstituencyWithMember(Constituency):
    # The sitting Member, or None while the Constituency is vacant.
    member: MemberBrief | None


class ListSources(BaseModel):
    """Where a list of Constituencies comes from: who holds each comes from the Member
    list, and the vacant Constituencies it cannot name from the vacancy list."""

    members: Source
    vacant_constituencies: Source | None


class Search(BaseModel):
    query: str
    # True when nothing matched as written, and the results are near spellings.
    near_spellings: bool
    results: list[ConstituencyWithMember]
    sources: ListSources | None


class StateBrief(BaseModel):
    name: str
    slug: str
    constituencies: int
    vacant: int


class States(BaseModel):
    states: list[StateBrief]
    sources: ListSources | None


class State(BaseModel):
    name: str
    slug: str
    constituencies: list[ConstituencyWithMember]
    sources: ListSources | None


class PartyAsOf(Party):
    # The date of the latest daily snapshot, and of the first one: Party history starts there.
    as_of: dt.date
    recorded_since: dt.date


class TimeInHouse(BaseModel):
    """A Member's time in the House: from their first to their last Sitting in the
    attendance lists."""

    first_sitting: dt.date
    last_sitting: dt.date


class NotRequired(BaseModel):
    """Sittings on which the register marks the Member "not required" to sign (NR), put
    down to the Office they held that day; `office` is None for those no loaded Office
    explains. They are left out of both numbers of the figure."""

    office: Office | None
    sittings: int


class HouseAverage(BaseModel):
    # The average, over the Members the figure applies to, of the part of their own
    # Sittings on which they signed; and how many Members that is.
    share: float
    members: int


class MemberAttendance(BaseModel):
    """Signed the register on `signed` of `sittings` Sittings, over the Member's own time
    in the House. `sittings` is 0 when the figure applies on none of them: it is then
    "not applicable", never zero."""

    signed: int
    sittings: int
    not_required: list[NotRequired]
    house_average: HouseAverage | None
    # The latest Sitting whose attendance list is loaded: Attendance is "data up to" it.
    data_up_to: dt.date
    # sansad.in's attendance page, as the lists were fetched (the earliest fetch).
    source: Source


class Member(BaseModel):
    slug: str
    mpsno: int
    name: str
    # Whether the Member was in sansad.in's list of sitting Members at the last load.
    sitting: bool
    constituency: Constituency
    party: PartyAsOf
    lok_sabhas: list[int]
    # Our own copy is served at /people/{mpsno}/photo; this credits the original.
    photo: Source | None
    profile_url: str
    # The Member list that last named the Member, credited to their profile page.
    source: Source
    # The Person's page, which gathers all their Memberships.
    person_slug: str
    # Every Office the Person held during the 18th Lok Sabha.
    offices: list[Office]
    # The Private Member's Bills they introduced, newest first.
    private_members_bills: list[BillBrief]
    # The Bills list of each House whose Bills are listed, as fetched; none until the
    # Bills are loaded.
    bills_sources: list[Source]
    # None until the Member is in a loaded attendance list.
    time_in_house: TimeInHouse | None
    attendance: MemberAttendance | None
    # None until Questions are loaded and the Member is in a loaded attendance list.
    questions: MemberQuestions | None


class MinistryBrief(BaseModel):
    slug: str
    name: str


class Office(BaseModel):
    kind: OfficeKind
    # A Minister's level, None for any other Office.
    level: MinisterLevel | None
    ministries: list[MinistryBrief]
    first_date: dt.date
    # None while the Office is still held, and when it is over but its last day is not
    # published (`end_not_published`).
    last_date: dt.date | None
    end_not_published: bool
    # The page that gives its dates.
    source: Source


class AskerBrief(BaseModel):
    """A Member who asked a Question, and their page."""

    slug: str
    name: str


class QuestionBrief(BaseModel):
    """A Question as lists show it. Its subject is shown; the question and answer are
    linked from its own page, never reproduced (ADR 0004)."""

    slug: str
    session: int
    type: QuestionType
    # Numbered within its Session and type.
    number: int
    answer_date: dt.date
    subject: str
    # The Ministry it was put to, if one of that name is loaded, and the Ministry as the
    # source names it ("ATOMIC ENERGY").
    ministry: MinistryBrief | None
    ministry_as_given: str
    # Every Member who asked it, by name: each asker of a joint Question asked it.
    askers: list[AskerBrief]


class Question(QuestionBrief):
    # False when sansad.in dates the answer to a day that is not a Sitting, by the debates
    # or the calendar, as it does a whole day's answers on 13 Mar 2025 and 19 and 20 Mar
    # 2026: the answer date then has no Sitting page.
    at_sitting: bool
    # The askers' names as the Question prints them, in its order, each once.
    askers_as_given: list[str]
    # The official question and answer, in English and in Hindi (PDF on sansad.in).
    pdf_url: str | None
    pdf_url_hindi: str | None
    # sansad.in's Questions and answers page, as the Question was fetched.
    source: Source


class QuestionCounts(BaseModel):
    """How many Questions were answered: starred (orally) and unstarred (in writing)."""

    answered: int
    starred: int
    unstarred: int


class QuestionsSource(BaseModel):
    # The latest Sitting at which loaded Questions were answered: Questions are "data up to" it.
    data_up_to: dt.date
    # sansad.in's Questions and answers page, as the Members' lists were fetched (the earliest).
    source: Source


class SittingQuestions(QuestionCounts, QuestionsSource):
    # The Questions answered at the Sitting, starred first, each type in number order. Empty
    # for a Sitting after `data_up_to`: its answers are not published yet.
    questions: list[QuestionBrief]


class SessionQuestions(QuestionCounts, QuestionsSource):
    pass


class QuestionsNotApplicable(BaseModel):
    """Sittings the figure is not measured over, because of the Office held on them."""

    office: Office | None
    sittings: int


class QuestionsHouseAverage(BaseModel):
    """The House average for as many Sittings as this Member's: the mean, over the
    `members` Members the figure applies to, of the Questions each asked per Sitting of
    their own, times this Member's `sittings`."""

    asked: float
    starred: float
    unstarred: float
    members: int


class MemberQuestions(BaseModel):
    """Asked `asked` Questions (`starred` and `unstarred`), a joint Question counting for
    each asker, measured over the `sittings` Sittings of the Member's time in the House at
    which Questions were answered, less those on which they held an Office whose holders
    ask none (`not_applicable`). The count takes every Question answered in that time, on a
    day they held no such Office, including the few sansad.in dates to a day that is not a
    Sitting. `sittings` is 0 when the figure applies on none of them: it is then "not
    applicable", never zero."""

    asked: int
    starred: int
    unstarred: int
    # How many of them they asked jointly: other Members' lists include them too.
    joint: int
    sittings: int
    not_applicable: list[QuestionsNotApplicable]
    house_average: QuestionsHouseAverage | None
    # Every Question they are named on, latest first.
    questions: list[QuestionBrief]
    data_up_to: dt.date
    # sansad.in's Questions and answers page, as the Member's list was fetched.
    source: Source


class MinistrySession(BaseModel):
    session: int
    answered: int


class MinistryQuestions(QuestionsSource):
    # How many of its Questions were answered in each Session, latest first.
    sessions: list[MinistrySession]
    # The Session whose Questions are listed: the one asked for, if it answered any in it,
    # or else the latest. None when it has answered none.
    session: int | None
    # Its Questions answered in that Session, latest first.
    questions: list[QuestionBrief]


class Membership(BaseModel):
    slug: str
    lok_sabha: int
    constituency: Constituency
    sitting: bool


class Person(BaseModel):
    slug: str
    name: str
    # "LS" for a Member of the Lok Sabha; "RS" for a Minister who sits in the Rajya
    # Sabha, who has no Lok Sabha Membership and so no Record.
    house: House
    # Our own copy is served at /people/{slug}/photo; this credits the original.
    photo: Source | None
    memberships: list[Membership]
    offices: list[Office]
    profile_url: str
    # Where their name and photo come from.
    source: Source | None
    # The Government Bills whose text as introduced names them in charge, newest first.
    # A Member's Private Member's Bills are on their Member page.
    bills_in_charge: list[BillBrief]
    # The Bills list of each House whose Bills are listed, as fetched; none until the
    # Bills are loaded.
    bills_sources: list[Source]


class ConstituencyMember(BaseModel):
    slug: str
    name: str
    party: Party
    sitting: bool
    # None until the Member is in a loaded attendance list.
    time_in_house: TimeInHouse | None


class Vacancy(BaseModel):
    """A period when the Constituency had no Member: from the seat falling vacant until the
    next Member's first Sitting."""

    # The day the seat fell vacant, as the outgoing Member's position history publishes it
    # (`since_source`); where no day is published, or no Member held the seat before, the
    # first Sitting at which no Member sat for it.
    since: dt.date
    since_source: Source | None
    # The first Sitting of the Member who came next; None while it lasts.
    until: dt.date | None
    # The Sittings with a loaded attendance list within it at which no Member sat.
    sittings: int


class ConstituencyPage(Constituency):
    # The sitting Member, or None while the Constituency is vacant.
    member: MemberBrief | None
    # Every Member who held it in the 18th Lok Sabha, earliest first, and its Vacancies.
    members: list[ConstituencyMember]
    vacancies: list[Vacancy]
    # Who holds it comes from the Member list, and their dates from the attendance lists
    # (sansad.in's attendance page, as of the earliest fetch).
    sources: ListSources | None
    attendance_source: Source | None
    # The latest Sitting whose attendance list is loaded.
    data_up_to: dt.date | None


class PersonBrief(BaseModel):
    slug: str
    name: str


class MinistryHolder(BaseModel):
    """A Minister who holds a Ministry today, and since when."""

    person: PersonBrief
    level: MinisterLevel
    first_date: dt.date
    source: Source


class Ministry(BaseModel):
    slug: str
    name: str
    # Who holds it today, most senior level first.
    ministers: list[MinistryHolder]
    # The Council of Ministers list the Ministers were checked against.
    source: Source | None


class MinistryPage(Ministry):
    # None until Questions are loaded.
    questions: MinistryQuestions | None
    # Its Government Bills, newest first.
    bills: list[BillBrief]
    # The Bills list of each House whose Bills are listed, as fetched; none until the
    # Bills are loaded.
    bills_sources: list[Source]


class Ministries(BaseModel):
    ministries: list[Ministry]
    source: Source | None


class BillBrief(BaseModel):
    slug: str
    # The House it was introduced in, which numbers it as it writes numbers: "158", "LIV".
    house: House
    number: str
    year: int
    title: str
    kind: BillKind
    # In the Bills list's words, except where the list's own dates show the Bill went
    # further (an assent date with the status Passed), which the loader reports; None when
    # its entries give more than one status and its dates do not settle which.
    status: BillStatus | None
    introduced_date: dt.date


class BillStage(BaseModel):
    stage: Stage
    # The House that introduced or passed it; None for the President's assent.
    house: House | None
    # None until the Bill reaches the stage, and for a stage it is past but the source
    # gives no date for.
    date: dt.date | None


class InCharge(BaseModel):
    """Who is in charge of a Bill: the Minister for a Government Bill, the Member who
    introduced a Private Member's Bill."""

    # As the source gives it: the line on the back cover of a Government Bill's text
    # ("Shri Amit Shah, Minister of Home Affairs and Cooperation"), or the Member's name
    # in the Bills list ("Shashi Tharoor Dr.").
    as_given: str
    # The Person it names; None when the name matches no one loaded, or more than one.
    person: PersonBrief | None
    # Their Member page, for the Member in charge of a Private Member's Bill.
    member_slug: str | None
    # The Bill's text, for a Minister; the Bills list, for a Member.
    source: Source


class Act(BaseModel):
    number: str
    year: int | None


class Document(BaseModel):
    kind: BillDocument
    url: str


class Bill(BillBrief):
    category: str | None
    # The Ministry it belongs to, when the Bills list's name for it matches one loaded;
    # `ministry_as_given` is that name as the list writes it ("HOME AFFAIRS").
    ministry: MinistryBrief | None
    ministry_as_given: str | None
    in_charge: InCharge | None
    # Its stages in both Houses: introduced and passed in its own House, passed in the
    # other, then assent, each with its own date.
    stages: list[BillStage]
    act: Act | None
    # Links to the official texts on sansad.in; DOGE does not keep copies (ADR 0004).
    documents: list[Document]
    # The Bills list, credited to the House it was introduced in.
    source: Source


class Bills(BaseModel):
    # Newest first.
    bills: list[BillBrief]
    sources: list[Source]


class BillMoved(BaseModel):
    """A Bill that reached one or more of the Lok Sabha's stages on a day."""

    bill: BillBrief
    stages: list[BillStage]


def create_app(engine: Engine, clock: Clock) -> FastAPI:
    app = FastAPI(title="DOGE read API")
    # It leaves JPEG, PNG and WebP bodies, the photos, as they are.
    app.add_middleware(GZipMiddleware, minimum_size=500, compresslevel=5)
    house_cache = _HouseCache()

    @app.get("/today")
    def get_today() -> Today:
        day = today(clock)
        with engine.connect() as connection:
            found = classify(day, read_calendar(connection))
            sitting_today = found.state is DayState.SITTING_DAY
            papers = _day_papers(connection, day) if sitting_today else None
            video = _live_video(connection) if sitting_today else None
            coming = found.next_sitting_day
            coming_papers = _day_papers(connection, coming.date) if coming else None
            source = _source(connection, SITTING_DAYS)
        period, recess = found.period, found.recess
        return Today(
            date=day,
            state=found.state,
            session=found.session,
            sitting_period=(
                SittingPeriod(number=period.number, first_date=period.first, last_date=period.last) if period else None
            ),
            recess=(
                Recess(after_sitting_period=recess.before.number, first_date=recess.first, last_date=recess.last)
                if recess
                else None
            ),
            sitting_day=(
                SittingDayNumber(number=found.sitting_day_number, of=found.sitting_days)
                if found.sitting_day_number and found.sitting_days
                else None
            ),
            papers=papers,
            live_video=video,
            next_sitting=(
                NextSitting(
                    date=coming.date, session=coming.session, days_away=(coming.date - day).days, papers=coming_papers
                )
                if coming and coming_papers
                else None
            ),
            next_session=(
                NextSession(
                    session=found.next_session.session,
                    first_date=found.next_session.first,
                    last_date=found.next_session.last,
                )
                if found.next_session
                else None
            ),
            source=source,
        )

    @app.get("/sessions")
    def get_sessions() -> Sessions:
        with engine.connect() as connection:
            days = _sitting_days(connection)
            sittings = _sittings(connection)
            periods = _sitting_periods(connection)
            source = _source(connection, SITTING_DAYS)
            numbers = sorted({row.session for row in (*days, *sittings)}, reverse=True)
            debates_source = _debates_source(connection, numbers)
        return Sessions(
            sessions=[
                SessionSummary(
                    session=number,
                    sitting_periods=[_period(p) for p in periods if p.session == number],
                    sittings=sum(1 for s in sittings if s.session == number),
                    scheduled=sum(1 for d in days if d.session == number and d.held is None),
                )
                for number in numbers
            ],
            source=source,
            debates_source=debates_source,
        )

    @app.get("/sessions/{number}")
    def get_session(number: int) -> Session:
        with engine.connect() as connection:
            days = _sitting_days(connection, number)
            sittings = [row.date for row in _sittings(connection, number)]
            periods = _sitting_periods(connection, number)
            source = _source(connection, SITTING_DAYS)
            debates_source = _debates_source(connection, [number])
            questions = _questions_source(connection)
            counts = _question_counts(connection, question.c.session == number) if questions else None
            dates = sorted({*sittings, *(d.date for d in days)})
            if not dates:
                raise HTTPException(404, f"Session {number} is not in the {LOK_SABHA}th Lok Sabha's calendar")
            first_date = periods[0].first_date if periods else dates[0]
            last_date = periods[-1].last_date if periods else dates[-1]
            bills_passed = _bill_briefs(
                connection,
                bill.c.passed_lok_sabha_date.between(first_date, last_date),
                order=(bill.c.passed_lok_sabha_date, bill.c.id),
            )
            bills_sources = _bills_sources(connection, bills_passed)
        scheduled = [d.date for d in days if d.held is None]
        return Session(
            session=number,
            first_date=first_date,
            last_date=last_date,
            sitting_periods=[
                SittingPeriodDays(
                    number=p.number,
                    first_date=p.first_date,
                    last_date=p.last_date,
                    sittings=[d for d in sittings if _within(d, p)],
                    scheduled=[d for d in scheduled if _within(d, p)],
                )
                for p in periods
            ],
            recesses=[
                Recess(
                    after_sitting_period=before.number,
                    first_date=before.last_date + dt.timedelta(days=1),
                    last_date=after.first_date - dt.timedelta(days=1),
                )
                for before, after in pairwise(periods)
                if after.first_date - before.last_date > dt.timedelta(days=1)
            ],
            not_held=[d.date for d in days if d.held is False],
            source=source,
            debates_source=debates_source,
            questions=(
                SessionQuestions(**counts.model_dump(), **questions.model_dump()) if questions and counts else None
            ),
            bills_passed=bills_passed,
            bills_sources=bills_sources,
        )

    @app.get("/sittings/{date}")
    def get_sitting(date: dt.date) -> Sitting:
        with engine.connect() as connection:
            row = connection.execute(
                select(sitting.c.session).where(sitting.c.lok_sabha == LOK_SABHA, sitting.c.date == date)
            ).first()
            if row is None:
                raise HTTPException(404, f"{date} is not a Sitting of the {LOK_SABHA}th Lok Sabha")
            period = next((p for p in _sitting_periods(connection, row.session) if _within(date, p)), None)
            source = _source(connection, SITTING_DAYS)
            debates_source = _debates_source(connection, [row.session])
            # Only the Lok Sabha's own stages: a Bill introduced in it or passed by it that
            # day. The Rajya Sabha's stages and assent are on the Bill's page.
            moved = connection.execute(
                select(bill)
                .where(
                    or_(
                        and_(bill.c.house == House.LOK_SABHA, bill.c.introduced_date == date),
                        bill.c.passed_lok_sabha_date == date,
                    )
                )
                .order_by(bill.c.house, bill.c.year, bill.c.id)
            ).all()
            bills = [
                BillMoved(
                    bill=_bill_brief(b),
                    stages=[s for s in _stages(b) if s.house == House.LOK_SABHA and s.date == date],
                )
                for b in moved
            ]
            bills_sources = _bills_sources(connection, [b.bill for b in bills])
            day_attendance = _sitting_attendance(connection, date)
            day_questions = _sitting_questions(connection, date)
            papers = _day_papers(connection, date)
        return Sitting(
            date=date,
            session=row.session,
            sitting_period=_period(period) if period else None,
            source=source,
            debates_source=debates_source,
            bills=bills,
            bills_sources=bills_sources,
            attendance=day_attendance,
            questions=day_questions,
            papers=papers,
        )

    @app.get("/search")
    def get_search(q: str = "") -> Search:
        with engine.connect() as connection:
            constituencies = _constituencies(connection)
            sources = _list_sources(connection)
        found = search(
            q,
            (Searchable(c, c.name, c.state, c.member.name if c.member else None) for c in constituencies),
        )
        return Search(query=q, near_spellings=found.near_spellings, results=found.items, sources=sources)

    @app.get("/states")
    def get_states() -> States:
        with engine.connect() as connection:
            rows = connection.execute(
                select(
                    constituency.c.state,
                    func.count().label("constituencies"),
                    func.count().filter(member.c.id.is_(None)).label("vacant"),
                )
                .select_from(constituency)
                .outerjoin(
                    member,
                    and_(
                        member.c.constituency_id == constituency.c.id,
                        member.c.sitting,
                        member.c.lok_sabha == LOK_SABHA,
                    ),
                )
                .group_by(constituency.c.state)
            ).all()
            sources = _list_sources(connection)
        return States(
            states=[
                StateBrief(
                    name=row.state,
                    slug=slugify(row.state),
                    constituencies=row.constituencies,
                    vacant=row.vacant,
                )
                for row in sorted(rows, key=lambda r: r.state)
            ],
            sources=sources,
        )

    @app.get("/states/{slug}")
    def get_state(slug: str) -> State:
        with engine.connect() as connection:
            states = connection.execute(select(constituency.c.state).distinct()).scalars()
            named = [state for state in states if slugify(state) == slug]
            constituencies = _constituencies(connection, constituency.c.state.in_(named)) if named else []
            sources = _list_sources(connection)
        if not constituencies:
            raise HTTPException(404, "No such state")
        return State(name=constituencies[0].state, slug=slug, constituencies=constituencies, sources=sources)

    @app.get("/members/{slug}")
    def get_member(slug: str) -> Member:
        latest, first = _latest_party(), _first_snapshot()
        with engine.connect() as connection:
            row = connection.execute(
                select(
                    member.c.id.label("member_id"),
                    member.c.slug,
                    member.c.sitting,
                    member.c.listed_at,
                    person.c.id.label("person_id"),
                    person.c.mpsno,
                    person.c.name,
                    person.c.lok_sabhas,
                    person.c.photo_url,
                    constituency.c.name.label("constituency"),
                    constituency.c.state,
                    latest.c.party,
                    latest.c.short_name,
                    latest.c.date.label("as_of"),
                    first.c.date.label("recorded_since"),
                    photo.c.fetched_at.label("photo_fetched_at"),
                )
                .join(person, person.c.mpsno == member.c.mpsno)
                .join(constituency, constituency.c.id == member.c.constituency_id)
                .join(latest, true())
                .join(first, true())
                .outerjoin(photo, photo.c.url == person.c.photo_url)
                .where(member.c.slug == slug, member.c.lok_sabha == LOK_SABHA)
            ).first()
            if row is None:
                raise HTTPException(404, "No such Member")
            offices = _offices(connection, row.person_id)
            private_members_bills = _bill_briefs(
                connection, bill.c.in_charge_person_id == row.person_id, bill.c.kind == BillKind.PRIVATE_MEMBER
            )
            bills_sources = _bills_sources(connection, private_members_bills)
            att, qs = house_cache.member_snapshots(connection)
            figure = att.figures.get(row.member_id)
            not_required = (
                _not_required(connection, row.member_id, qs.held.get(row.mpsno, []), offices)
                if figure
                else []
            )
            data_up_to, source = att.data_up_to, att.source
            questions = _member_questions(connection, row.member_id, row.mpsno, offices, qs)
        profile = profile_url(House.LOK_SABHA, row.mpsno)
        return Member(
            slug=row.slug,
            mpsno=row.mpsno,
            name=row.name,
            sitting=row.sitting,
            constituency=_constituency(row.constituency, row.state),
            party=PartyAsOf(
                name=row.party, short_name=row.short_name, as_of=row.as_of, recorded_since=row.recorded_since
            ),
            lok_sabhas=sorted(row.lok_sabhas),
            photo=(
                Source(credit=CREDIT, url=row.photo_url, fetched_at=row.photo_fetched_at.astimezone(IST))
                if row.photo_fetched_at
                else None
            ),
            profile_url=profile,
            source=Source(credit=CREDIT, url=profile, fetched_at=row.listed_at.astimezone(IST)),
            person_slug=_person_slug(row.mpsno, None, row.name),
            offices=offices,
            private_members_bills=private_members_bills,
            bills_sources=bills_sources,
            time_in_house=figure.time if figure else None,
            attendance=(
                MemberAttendance(
                    signed=figure.attendance.signed,
                    sittings=figure.attendance.sittings,
                    not_required=not_required,
                    house_average=att.house_average,
                    data_up_to=data_up_to,
                    source=source,
                )
                if figure and data_up_to and source
                else None
            ),
            questions=questions,
        )

    @app.get("/constituencies/{slug}")
    def get_constituency(slug: str) -> ConstituencyPage:
        with engine.connect() as connection:
            found = next(
                (row for row in connection.execute(select(constituency)).all() if _constituency_slug(row.name, row.state) == slug),
                None,
            )
            if found is None:
                raise HTTPException(404, "No such Constituency")
            latest = _latest_party()
            rows = connection.execute(
                select(
                    member.c.id,
                    member.c.mpsno,
                    member.c.slug,
                    member.c.sitting,
                    member.c.vacated_on,
                    member.c.vacated_fetched_at,
                    person.c.name,
                    latest.c.party,
                    latest.c.short_name,
                )
                .join(person, person.c.mpsno == member.c.mpsno)
                .outerjoin(latest, true())
                .where(member.c.constituency_id == found.id, member.c.lok_sabha == LOK_SABHA)
            ).all()
            att = house_cache.attendance(connection)
            figures = att.figures
            published = att.published
            sources = _list_sources(connection)
            data_up_to, attendance_source = att.data_up_to, att.source
        members = sorted(
            (
                ConstituencyMember(
                    slug=row.slug,
                    name=row.name,
                    party=Party(name=row.party, short_name=row.short_name),
                    sitting=row.sitting,
                    time_in_house=figures[row.id].time if row.id in figures else None,
                )
                for row in rows
            ),
            # Earliest first; one not yet in any attendance list last.
            key=lambda m: (m.time_in_house is None, m.time_in_house.first_sitting if m.time_in_house else None, m.name),
        )
        sitting_member = next((m for m in members if m.sitting), None)
        return ConstituencyPage(
            **_constituency(found.name, found.state).model_dump(),
            member=(
                MemberBrief(slug=sitting_member.slug, name=sitting_member.name, party=sitting_member.party)
                if sitting_member
                else None
            ),
            members=members,
            vacancies=_vacancies(
                [
                    _Tenure(
                        time=figures[row.id].time,
                        sitting=row.sitting,
                        vacated_on=row.vacated_on,
                        vacated_source=(
                            Source(
                                credit=CREDIT,
                                url=profile_url(House.LOK_SABHA, row.mpsno),
                                fetched_at=row.vacated_fetched_at.astimezone(IST),
                            )
                            if row.vacated_fetched_at
                            else None
                        ),
                    )
                    for row in rows
                    if row.id in figures
                ],
                published,
            ),
            sources=sources,
            attendance_source=attendance_source,
            data_up_to=data_up_to,
        )

    @app.get("/people/{slug}")
    def get_person(slug: str) -> Person:
        with engine.connect() as connection:
            row = connection.execute(
                select(person, photo.c.fetched_at.label("photo_fetched_at"))
                .outerjoin(photo, photo.c.url == person.c.photo_url)
                .where(_person_named(slug))
            ).first()
            if row is None:
                raise HTTPException(404, "No such Person")
            memberships = connection.execute(
                select(member.c.slug, member.c.lok_sabha, member.c.sitting, constituency.c.name, constituency.c.state)
                .join(constituency, constituency.c.id == member.c.constituency_id)
                .where(member.c.mpsno == row.mpsno)
                .order_by(member.c.lok_sabha.desc(), member.c.sitting.desc(), constituency.c.name)
            ).all()
            listed_at = connection.execute(
                select(func.max(member.c.listed_at)).where(member.c.mpsno == row.mpsno)
            ).scalar_one()
            offices = _offices(connection, row.id)
            council = _source(connection, MINISTERS)
            bills_in_charge = _bill_briefs(
                connection, bill.c.in_charge_person_id == row.id, bill.c.kind == BillKind.GOVERNMENT
            )
            bills_sources = _bills_sources(connection, bills_in_charge)
        house = House.LOK_SABHA if row.mpsno is not None else House.RAJYA_SABHA
        number = row.mpsno if house is House.LOK_SABHA else row.rs_mpsno
        profile = profile_url(house, number)
        if house is House.LOK_SABHA:
            source = Source(credit=CREDIT, url=profile, fetched_at=listed_at.astimezone(IST)) if listed_at else None
        else:
            source = _council(council)
        return Person(
            slug=_person_slug(row.mpsno, row.rs_mpsno, row.name),
            name=row.name,
            house=house,
            photo=(
                Source(
                    credit=_credit(house),
                    url=row.photo_url,
                    fetched_at=row.photo_fetched_at.astimezone(IST),
                )
                if row.photo_fetched_at
                else None
            ),
            memberships=[
                Membership(
                    slug=m.slug, lok_sabha=m.lok_sabha, constituency=_constituency(m.name, m.state), sitting=m.sitting
                )
                for m in memberships
            ],
            offices=offices,
            profile_url=profile,
            source=source,
            bills_in_charge=bills_in_charge,
            bills_sources=bills_sources,
        )

    @app.get("/people/{slug}/photo")
    def get_photo(slug: str, if_none_match: Annotated[list[str] | None, Header()] = None) -> Response:
        with engine.connect() as connection:
            row = connection.execute(
                select(photo.c.media_type, photo.c.content)
                .join(person, person.c.photo_url == photo.c.url)
                .where(_person_named(slug))
            ).first()
        if row is None:
            raise HTTPException(404, "No photo")
        etag = f'"{hashlib.sha256(row.content).hexdigest()[:32]}"'
        headers = {"ETag": etag, "Cache-Control": "public, max-age=86400"}
        if _names_etag(if_none_match or [], etag):
            return Response(status_code=304, headers=headers)
        return Response(content=row.content, media_type=row.media_type, headers=headers)

    @app.head("/people/{slug}/photo")
    def head_photo(slug: str, if_none_match: Annotated[list[str] | None, Header()] = None) -> Response:
        with engine.connect() as connection:
            row = connection.execute(
                select(
                    photo.c.media_type,
                    func.octet_length(photo.c.content).label("content_length"),
                    func.left(func.encode(func.sha256(photo.c.content), "hex"), 32).label("digest"),
                )
                .join(person, person.c.photo_url == photo.c.url)
                .where(_person_named(slug))
            ).first()
        if row is None:
            raise HTTPException(404, "No photo")
        etag = f'"{row.digest}"'
        headers = {"ETag": etag, "Cache-Control": "public, max-age=86400"}
        if _names_etag(if_none_match or [], etag):
            return Response(status_code=304, headers=headers)
        return Response(
            content=b"",
            media_type=row.media_type,
            headers={**headers, "Content-Length": str(row.content_length)},
        )

    @app.get("/ministries")
    def get_ministries() -> Ministries:
        day = today(clock)
        with engine.connect() as connection:
            rows = connection.execute(select(ministry).order_by(ministry.c.name)).all()
            holders = _holders(connection, day)
            source = _source(connection, MINISTERS)
        return Ministries(
            ministries=[
                Ministry(slug=row.slug, name=row.name, ministers=holders.get(row.id, []), source=_council(source))
                for row in sorted(rows, key=lambda row: _sort_name(row.name))
            ],
            source=_council(source),
        )

    @app.get("/ministries/{slug}")
    def get_ministry(slug: str, session: int | None = None) -> MinistryPage:
        """A Ministry with its Ministers today, its Government Bills, and its Questions of one
        Session: `session`, or else the latest in which it answered any."""
        day = today(clock)
        with engine.connect() as connection:
            row = connection.execute(select(ministry).where(ministry.c.slug == slug)).first()
            if row is None:
                raise HTTPException(404, "No such Ministry")
            holders = _holders(connection, day, row.id)
            source = _source(connection, MINISTERS)
            questions = _ministry_questions(connection, row.id, session)
            bills = _bill_briefs(connection, bill.c.ministry_id == row.id, bill.c.kind == BillKind.GOVERNMENT)
            bills_sources = _bills_sources(connection, bills)
        return MinistryPage(
            slug=row.slug,
            name=row.name,
            ministers=holders.get(row.id, []),
            source=_council(source),
            questions=questions,
            bills=bills,
            bills_sources=bills_sources,
        )

    @app.get("/questions/{slug}")
    def get_question(slug: str) -> Question:
        with engine.connect() as connection:
            row = connection.execute(
                select(question).where(question.c.slug == slug, question.c.lok_sabha == LOK_SABHA)
            ).first()
            if row is None:
                raise HTTPException(404, "No such Question")
            (brief,) = _question_briefs(connection, question.c.id == row.id)
            at_sitting = connection.execute(
                select(exists().where(sitting.c.lok_sabha == LOK_SABHA, sitting.c.date == row.answer_date))
            ).scalar_one()
        return Question(
            **brief.model_dump(),
            at_sitting=at_sitting,
            askers_as_given=row.askers_as_given,
            pdf_url=row.pdf_url,
            pdf_url_hindi=row.pdf_url_hindi,
            source=Source(credit=CREDIT, url=QUESTIONS_PAGE, fetched_at=row.fetched_at.astimezone(IST)),
        )

    @app.get("/bills")
    def get_bills() -> Bills:
        with engine.connect() as connection:
            bills = _bill_briefs(connection)
            return Bills(bills=bills, sources=_bills_sources(connection, bills))

    @app.get("/bills/{slug}")
    def get_bill(slug: str) -> Bill:
        with engine.connect() as connection:
            row = connection.execute(select(bill).where(bill.c.slug == slug)).first()
            if row is None:
                raise HTTPException(404, "No such Bill")
            documents = connection.execute(
                select(bill_document.c.kind, bill_document.c.url).where(bill_document.c.bill_id == row.id)
            ).all()
            in_charge = _in_charge(connection, row, documents)
            matched = connection.execute(select(ministry).where(ministry.c.id == row.ministry_id)).first()
        house = House(row.house)
        return Bill(
            **_bill_brief(row).model_dump(),
            category=row.category,
            ministry=MinistryBrief(slug=matched.slug, name=matched.name) if matched else None,
            ministry_as_given=row.ministry,
            in_charge=in_charge,
            stages=_stages(row),
            act=Act(number=row.act_number, year=row.act_year) if row.act_number else None,
            documents=[
                Document(kind=d.kind, url=d.url)
                for d in sorted(documents, key=lambda d: list(BillDocument).index(BillDocument(d.kind)))
            ],
            source=Source(credit=_credit(house), url=BILLS_PAGES[house], fetched_at=row.fetched_at.astimezone(IST)),
        )

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


def _names_etag(if_none_match: Sequence[str], etag: str) -> bool:
    """Whether a request's If-None-Match headers name the ETag, or any at all with `*`. A weak
    ETag (`W/"..."`) counts as its strong one, as RFC 9110 has it for this header."""
    return any(value.strip() == "*" or etag in re.findall(r'"[^"]*"', value) for value in if_none_match)


# The papers every Sitting day has: its List of Business, and the Bulletins Part I (the
# record of its proceedings) and Part II.
EXPECTED_PAPERS = (PaperKind.LIST_OF_BUSINESS, PaperKind.BULLETIN_1, PaperKind.BULLETIN_2)
PAPER_ORDER = list(PaperKind)


def _day_papers(connection: Connection, day: dt.date) -> DayPapers:
    """A day's papers and uncorrected debates, as collected so far."""
    rows = connection.execute(select(day_paper).where(day_paper.c.date == day)).all()
    papers = sorted(
        (row for row in rows if row.kind != PaperKind.UNCORRECTED_DEBATE),
        key=lambda row: (PAPER_ORDER.index(PaperKind(row.kind)), int(row.part or 0)),
    )
    debates = [row for row in rows if row.kind == PaperKind.UNCORRECTED_DEBATE]
    full_day = next((row for row in debates if row.part == FULL_DAY), None)
    debates_fetched = _source(connection, uncorrected_debates_source(day))
    hours = [
        (row, debate_hour(row.part))
        for row in sorted((row for row in debates if row.part != FULL_DAY), key=lambda row: in_sitting_order(row.part))
    ]
    return DayPapers(
        date=day,
        papers=[
            Paper(kind=row.kind, number=int(row.part) if row.part else None, **_published(row)) for row in papers
        ],
        waiting=[kind for kind in EXPECTED_PAPERS if kind not in {row.kind for row in papers}],
        uncorrected_debates=[DebateHour(starts=starts, ends=ends, **_published(row)) for row, (starts, ends) in hours],
        uncorrected_full_day=Published(**_published(full_day)) if full_day else None,
        source=_source(connection, day_papers_source(day)),
        uncorrected_debates_source=(
            Source(credit=CREDIT, url=DEBATES_PAGE, fetched_at=debates_fetched.fetched_at) if debates_fetched else None
        ),
        papers_page=LOK_SABHA_HOME,
    )


def _published(row: Any) -> dict[str, Any]:
    return {
        "url": row.url,
        "first_seen_at": None if row.found_late else row.first_seen_at.astimezone(IST),
        "replaced_at": row.replaced_at.astimezone(IST) if row.replaced_at else None,
    }


def _live_video(connection: Connection) -> LiveVideo | None:
    """The Lok Sabha's live video, once its address is loaded."""
    url = connection.execute(select(live_video.c.url).where(live_video.c.house == House.LOK_SABHA)).scalar()
    source = _source(connection, LIVE_VIDEO)
    return LiveVideo(url=url, source=source) if url and source else None


def _within(date: dt.date, period: Any) -> bool:
    return bool(period.first_date <= date <= period.last_date)


def _period(row: Any) -> SittingPeriod:
    return SittingPeriod(number=row.number, first_date=row.first_date, last_date=row.last_date)


def _sitting_days(connection: Connection, session: int | None = None) -> Sequence[Any]:
    """The 18th Lok Sabha's Sitting days, of one Session or all, in date order."""
    query = select(sitting_day.c.session, sitting_day.c.date, sitting_day.c.held).where(
        sitting_day.c.lok_sabha == LOK_SABHA
    )
    if session is not None:
        query = query.where(sitting_day.c.session == session)
    return connection.execute(query.order_by(sitting_day.c.date)).all()


def _sitting_periods(connection: Connection, session: int | None = None) -> Sequence[Any]:
    """The 18th Lok Sabha's Sitting periods, of one Session or all, in order."""
    query = select(sitting_period).where(sitting_period.c.lok_sabha == LOK_SABHA)
    if session is not None:
        query = query.where(sitting_period.c.session == session)
    return connection.execute(query.order_by(sitting_period.c.session, sitting_period.c.number)).all()



def _constituencies(connection: Connection, where: ColumnElement[bool] = true()) -> list[ConstituencyWithMember]:
    """Every Constituency, or those that `where` picks, with its sitting Member, or none
    while it is vacant, in order of state and then Constituency."""
    latest = _latest_parties()
    rows = connection.execute(
        select(
            constituency.c.name.label("constituency"),
            constituency.c.state,
            member.c.slug,
            person.c.name,
            party.c.name.label("party"),
            party.c.short_name,
        )
        .outerjoin(
            member,
            and_(
                member.c.constituency_id == constituency.c.id,
                member.c.sitting,
                member.c.lok_sabha == LOK_SABHA,
            ),
        )
        .outerjoin(person, person.c.mpsno == member.c.mpsno)
        .outerjoin(latest, latest.c.member_id == member.c.id)
        .outerjoin(party, party.c.id == latest.c.party_id)
        .where(where)
        .order_by(constituency.c.state, constituency.c.name)
    ).all()
    return [
        ConstituencyWithMember(
            **_constituency(row.constituency, row.state).model_dump(),
            member=(
                MemberBrief(slug=row.slug, name=row.name, party=Party(name=row.party, short_name=row.short_name))
                if row.slug
                else None
            ),
        )
        for row in rows
    ]


def _constituency(name: str, state: str) -> Constituency:
    return Constituency(name=name, state=state, state_slug=slugify(state), slug=_constituency_slug(name, state))


def _constituency_slug(name: str, state: str) -> str:
    """A Constituency's address, as its Members' addresses end: "wayanad-keralam"."""
    return slugify(f"{name} {state}")


def _latest_parties() -> FromClause:
    """Each Member's latest Party snapshot id, picked once per Member before joining
    `party` so only one row per Member is joined."""
    return (
        select(party_snapshot.c.member_id, party_snapshot.c.party_id)
        .ext(distinct_on(party_snapshot.c.member_id))
        .order_by(party_snapshot.c.member_id, party_snapshot.c.date.desc())
        .subquery()
    )


def _latest_party() -> FromClause:
    """The latest Party snapshot of the Member in the same row, with the Party's names. It
    is looked up for each Member of the query, so only theirs are read, not every snapshot."""
    return (
        select(party_snapshot.c.date, party.c.name.label("party"), party.c.short_name)
        .join(party, party.c.id == party_snapshot.c.party_id)
        .where(party_snapshot.c.member_id == member.c.id)
        .order_by(party_snapshot.c.date.desc())
        .limit(1)
        .lateral()
    )


def _first_snapshot() -> FromClause:
    """The date of the first Party snapshot of the Member in the same row: their Party
    history starts there."""
    return (
        select(party_snapshot.c.date)
        .where(party_snapshot.c.member_id == member.c.id)
        .order_by(party_snapshot.c.date)
        .limit(1)
        .lateral()
    )


def _source(connection: Connection, record_type: str) -> Source | None:
    """Where a kind of record was last loaded from, and when."""
    row = connection.execute(select(record_source).where(record_source.c.record_type == record_type)).first()
    return Source(credit=CREDIT, url=row.url, fetched_at=row.fetched_at.astimezone(IST)) if row else None


_PERSON_KEY = re.compile(r"(rs-)?(\d+)(?:-.*)?")


def _person_slug(mpsno: int | None, rs_mpsno: int | None, name: str) -> str:
    """A Person's address: their Lok Sabha number, or "rs-" and their Rajya Sabha number,
    then their name, which may change: "4022-d-purandeswari", "rs-2288-nirmala-sitharaman"."""
    key = str(mpsno) if mpsno is not None else f"rs-{rs_mpsno}"
    return f"{key}-{slugify(name)}"


def _person_named(slug: str) -> ColumnElement[bool]:
    """Finds a Person by the number their address begins with; the name part can be stale."""
    match = _PERSON_KEY.fullmatch(slug)
    if match is None:
        return person.c.id.is_(None)
    number = int(match.group(2))
    return person.c.rs_mpsno == number if match.group(1) else person.c.mpsno == number


def _office_source(row: Any) -> Source:
    """The page an Office's dates come from: a position history on the Member's or
    Minister's profile, credited to their own House, or one of the Lok Sabha's pages."""
    credit = RAJYA_SABHA_CREDIT if row.source_url.startswith(f"{SANSAD}/rs/") else CREDIT
    return Source(credit=credit, url=row.source_url, fetched_at=row.fetched_at.astimezone(IST))


def _offices(connection: Connection, person_id: int) -> list[Office]:
    """A Person's Offices, those still held first, then the latest first."""
    rows = connection.execute(
        select(office).where(office.c.person_id == person_id).order_by(office.c.first_date.desc(), office.c.id)
    ).all()
    ministries = _office_ministries(connection, [row.id for row in rows])
    offices = [
        Office(
            kind=row.kind,
            level=row.level,
            ministries=ministries.get(row.id, []),
            first_date=row.first_date,
            last_date=row.last_date,
            end_not_published=row.end_not_published,
            source=_office_source(row),
        )
        for row in rows
    ]
    return sorted(
        offices,
        key=lambda o: (o.last_date is not None, -o.first_date.toordinal(), SENIORITY.index(o.level) if o.level else 0),
    )


def _office_ministries(connection: Connection, office_ids: list[int]) -> dict[int, list[MinistryBrief]]:
    found: dict[int, list[MinistryBrief]] = {}
    if not office_ids:
        return found
    for row in connection.execute(
        select(office_ministry.c.office_id, ministry.c.slug, ministry.c.name)
        .join(ministry, ministry.c.id == office_ministry.c.ministry_id)
        .where(office_ministry.c.office_id.in_(office_ids))
        .order_by(office_ministry.c.office_id, ministry.c.name)
    ):
        found.setdefault(row.office_id, []).append(MinistryBrief(slug=row.slug, name=row.name))
    return found


def _holders(connection: Connection, day: dt.date, ministry_id: int | None = None) -> dict[int, list[MinistryHolder]]:
    """Who holds each Ministry on a day, most senior level first, then by name."""
    query = (
        select(
            office_ministry.c.ministry_id,
            office.c.level,
            office.c.first_date,
            office.c.source_url,
            office.c.fetched_at,
            person.c.mpsno,
            person.c.rs_mpsno,
            person.c.name,
        )
        .join(office, office.c.id == office_ministry.c.office_id)
        .join(person, person.c.id == office.c.person_id)
        .where(
            office.c.kind == OfficeKind.MINISTER,
            office.c.first_date <= day,
            or_(office.c.last_date.is_(None), office.c.last_date >= day),
            # Over, though its last day is not published: not held today.
            ~office.c.end_not_published,
        )
    )
    if ministry_id is not None:
        query = query.where(office_ministry.c.ministry_id == ministry_id)
    holders: dict[int, list[MinistryHolder]] = {}
    for row in sorted(connection.execute(query).all(), key=lambda r: (SENIORITY.index(r.level), r.name)):
        holders.setdefault(row.ministry_id, []).append(
            MinistryHolder(
                person=PersonBrief(slug=_person_slug(row.mpsno, row.rs_mpsno, row.name), name=row.name),
                level=row.level,
                first_date=row.first_date,
                source=_office_source(row),
            )
        )
    return holders


def _council(source: Source | None) -> Source | None:
    """The Council of Ministers list's fetch, credited to its page on sansad.in."""
    return Source(credit=CREDIT, url=COUNCIL_PAGE, fetched_at=source.fetched_at) if source else None


def _sort_name(name: str) -> str:
    """Ministries in order of their subject: "Ministry of Defence" under D, as is the
    "Department of Space" under S."""
    return re.sub(r"^(?:ministry|department) of ", "", name.lower())


def _sittings(connection: Connection, session: int | None = None) -> Sequence[Any]:
    """The 18th Lok Sabha's Sittings, of one Session or all, in date order."""
    query = select(sitting.c.session, sitting.c.date).where(sitting.c.lok_sabha == LOK_SABHA)
    if session is not None:
        query = query.where(sitting.c.session == session)
    return connection.execute(query.order_by(sitting.c.date)).all()


def _debates_source(connection: Connection, sessions: Collection[int]) -> Source | None:
    """Where these Sessions' Sittings come from: their debate dates, credited to sansad.in's
    page for their debates, as of the earliest fetched."""
    fetched_at = connection.execute(
        select(func.min(record_source.c.fetched_at)).where(
            record_source.c.record_type.in_([debate_dates_source(n) for n in sessions])
        )
    ).scalar_one()
    return Source(credit=CREDIT, url=DEBATES_PAGE, fetched_at=fetched_at.astimezone(IST)) if fetched_at else None


def _list_sources(connection: Connection) -> ListSources | None:
    members = _source(connection, MEMBERS)
    if members is None:
        return None
    return ListSources(
        members=Source(credit=CREDIT, url=MEMBERS_PAGE, fetched_at=members.fetched_at),
        vacant_constituencies=_source(connection, VACANT_CONSTITUENCIES),
    )


def _credit(house: House) -> str:
    return CREDIT if house is House.LOK_SABHA else RAJYA_SABHA_CREDIT


def _bill_brief(row: Any) -> BillBrief:
    return BillBrief(
        slug=row.slug,
        house=row.house,
        number=row.number,
        year=row.year,
        title=row.title,
        kind=row.kind,
        status=row.status,
        introduced_date=row.introduced_date,
    )


_BILL_BRIEF_COLUMNS = (
    bill.c.slug,
    bill.c.house,
    bill.c.number,
    bill.c.year,
    bill.c.title,
    bill.c.kind,
    bill.c.status,
    bill.c.introduced_date,
)


def _bill_briefs(
    connection: Connection, *where: ColumnElement[bool], order: Sequence[Any] = (bill.c.introduced_date.desc(), bill.c.id)
) -> list[BillBrief]:
    """The Bills that meet every condition, newest first unless `order` says otherwise."""
    rows = connection.execute(select(*_BILL_BRIEF_COLUMNS).where(*where).order_by(*order)).fetchall()
    return [_bill_brief(row) for row in rows]


def _stages(row: Any) -> list[BillStage]:
    """A Bill's stages in both Houses: introduced and passed in its own House, passed in
    the other, then assent."""
    own = House(row.house)
    other = House.RAJYA_SABHA if own is House.LOK_SABHA else House.LOK_SABHA
    passed = {House.LOK_SABHA: row.passed_lok_sabha_date, House.RAJYA_SABHA: row.passed_rajya_sabha_date}
    return [
        BillStage(stage=Stage.INTRODUCED, house=own, date=row.introduced_date),
        BillStage(stage=Stage.PASSED, house=own, date=passed[own]),
        BillStage(stage=Stage.PASSED, house=other, date=passed[other]),
        BillStage(stage=Stage.ASSENTED, house=None, date=row.assented_date),
    ]


def _in_charge(connection: Connection, row: Any, documents: Sequence[Any]) -> InCharge | None:
    """Who is in charge of a Bill, with the Person their name matched and where it comes
    from: the back cover of a Government Bill's text, or the Bills list."""
    if row.in_charge is None:
        return None
    house = House(row.house)
    person_row = (
        connection.execute(select(person).where(person.c.id == row.in_charge_person_id)).first()
        if row.in_charge_person_id is not None
        else None
    )
    member_slug = None
    if row.kind == BillKind.PRIVATE_MEMBER and person_row is not None:
        member_slug = connection.execute(
            select(member.c.slug)
            .where(member.c.mpsno == person_row.mpsno, member.c.lok_sabha == LOK_SABHA)
            .order_by(member.c.sitting.desc(), member.c.listed_at.desc())
            .limit(1)
        ).scalar_one_or_none()
    text = text_as_introduced(documents)
    read_at = (
        connection.execute(select(bill_text.c.fetched_at).where(bill_text.c.url == text)).scalar_one_or_none()
        if row.kind == BillKind.GOVERNMENT and text
        else None
    )
    source = (
        Source(credit=_credit(house), url=text, fetched_at=read_at.astimezone(IST))
        if text and read_at
        else Source(credit=_credit(house), url=BILLS_PAGES[house], fetched_at=row.fetched_at.astimezone(IST))
    )
    return InCharge(
        as_given=row.in_charge,
        person=(
            PersonBrief(
                slug=_person_slug(person_row.mpsno, person_row.rs_mpsno, person_row.name), name=person_row.name
            )
            if person_row
            else None
        ),
        member_slug=member_slug,
        source=source,
    )


def _in_this_house[Q: Select[*tuple[Any, ...]]](query: Q) -> Q:
    """`query` of the attendance table, kept to the entries of the 18th Lok Sabha's Members."""
    return query.join(member, member.c.id == attendance.c.member_id).where(member.c.lok_sabha == LOK_SABHA)


# The same, as a condition: it lets a query that needs only the next date in the index stop there.
_BY_THIS_HOUSE = exists().where(member.c.id == attendance.c.member_id, member.c.lok_sabha == LOK_SABHA)


@dataclass(frozen=True)
class _Counted:
    """A Member's Attendance, counted from their codes, and the time in the House it is
    counted over."""

    attendance: Attendance
    time: TimeInHouse


@dataclass(frozen=True)
class _AttendanceSnapshot:
    figures: dict[int, _Counted]
    house_average: HouseAverage | None
    published: list[dt.date]
    data_up_to: dt.date | None
    source: Source | None


@dataclass(frozen=True)
class _QuestionsSnapshot:
    held: dict[int, list[HeldOffice]]
    figures: dict[int, _QuestionsCounted]
    average: tuple[PerSitting, int] | None
    loaded: QuestionsSource | None


def _source_version(
    connection: Connection, *, include_questions: bool
) -> tuple[tuple[Any, ...], dt.datetime | None, int, tuple[Any, ...] | None, dt.datetime | None, int]:
    """One round-trip version check covering every table read by the cached House-wide
    aggregates. Attendance and Questions rows are tracked by their `record_source` entries
    (written atomically in the loader's transaction); the smaller dimension tables are
    hashed directly so any change invalidates the cache immediately."""
    att_src = record_source.c.record_type.startswith(ATTENDANCE_SOURCES)
    q_src = record_source.c.record_type.startswith(QUESTIONS_SOURCES)
    mem = (
        select(
            func.count().label("mem_count"),
            func.bit_xor(
                func.hashtextextended(
                    func.concat(cast(member.c.id, Text), "|", cast(member.c.mpsno, Text), "|", cast(member.c.lok_sabha, Text)),
                    0,
                )
            ).label("mem_hash"),
        )
        .subquery()
    )
    rs = (
        select(
            func.count().filter(att_src).label("att_count"),
            func.min(record_source.c.fetched_at).filter(att_src).label("att_fetched"),
            func.max(record_source.c.fetched_at).filter(att_src).label("att_max_fetched"),
            func.bit_xor(
                func.hashtextextended(
                    func.concat(record_source.c.record_type, "|", cast(record_source.c.fetched_at, Text)),
                    0,
                )
            )
            .filter(att_src)
            .label("att_hash"),
            func.count().filter(q_src).label("q_count"),
            func.min(record_source.c.fetched_at).filter(q_src).label("q_fetched"),
            func.max(record_source.c.fetched_at).filter(q_src).label("q_max_fetched"),
            func.bit_xor(
                func.hashtextextended(
                    func.concat(record_source.c.record_type, "|", cast(record_source.c.fetched_at, Text)),
                    0,
                )
            )
            .filter(q_src)
            .label("q_hash"),
        )
        .subquery()
    )
    if not include_questions:
        row = connection.execute(select(rs, mem).select_from(rs.join(mem, true()))).one()
        att_version: tuple[Any, ...] = (
            row.att_count,
            row.att_fetched,
            row.att_max_fetched,
            row.att_hash,
            row.mem_count,
            row.mem_hash,
        )
        return att_version, row.att_fetched, row.att_count, None, row.q_fetched, row.q_count

    sit = (
        select(
            func.count().label("sit_count"),
            func.max(sitting.c.date).label("sit_max_date"),
            func.bit_xor(func.hashtextextended(cast(sitting.c.date, Text), 0)).label("sit_hash"),
        )
        .where(sitting.c.lok_sabha == LOK_SABHA)
        .subquery()
    )
    off = (
        select(
            func.count().label("off_count"),
            func.max(office.c.fetched_at).label("off_max_fetched"),
            func.bit_xor(
                func.hashtextextended(
                    func.concat(
                        cast(office.c.id, Text),
                        "|",
                        cast(office.c.person_id, Text),
                        "|",
                        office.c.kind,
                        "|",
                        func.coalesce(office.c.level, ""),
                        "|",
                        cast(office.c.first_date, Text),
                        "|",
                        func.coalesce(cast(office.c.last_date, Text), ""),
                    ),
                    0,
                )
            ).label("off_hash"),
        )
        .subquery()
    )
    per = (
        select(
            func.count().label("per_count"),
            func.bit_xor(
                func.hashtextextended(
                    func.concat(cast(person.c.id, Text), "|", func.coalesce(cast(person.c.mpsno, Text), "")),
                    0,
                )
            ).label("per_hash"),
        )
        .subquery()
    )
    row = connection.execute(
        select(rs, mem, sit, off, per).select_from(
            rs.join(mem, true()).join(sit, true()).join(off, true()).join(per, true())
        )
    ).one()
    att_version = (
        row.att_count,
        row.att_fetched,
        row.att_max_fetched,
        row.att_hash,
        row.mem_count,
        row.mem_hash,
    )
    q_version: tuple[Any, ...] = (
        att_version,
        row.q_count,
        row.q_fetched,
        row.q_max_fetched,
        row.q_hash,
        row.sit_count,
        row.sit_max_date,
        row.sit_hash,
        row.off_count,
        row.off_max_fetched,
        row.off_hash,
        row.per_count,
        row.per_hash,
    )
    return att_version, row.att_fetched, row.att_count, q_version, row.q_fetched, row.q_count


class _HouseCache:
    """Per-app in-process cache of House-wide attendance and question aggregates, keyed on
    the versions of every source table they read. Uses a lock so concurrent cold requests
    do not stampede the database."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._att_key: tuple[Any, ...] | None = None
        self._att_value: _AttendanceSnapshot | None = None
        self._q_key: tuple[Any, ...] | None = None
        self._q_value: _QuestionsSnapshot | None = None

    def _build_attendance(
        self, connection: Connection, att_fetched: dt.datetime | None
    ) -> _AttendanceSnapshot:
        figures = _attendance_figures(connection)
        published = _published_sittings(connection, figures.values())
        data_up_to = max((f.time.last_sitting for f in figures.values()), default=None)
        source = (
            Source(credit=CREDIT, url=ATTENDANCE_PAGE, fetched_at=att_fetched.astimezone(IST))
            if data_up_to is not None and att_fetched is not None
            else None
        )
        if data_up_to is None or source is None:
            data_up_to = None
        return _AttendanceSnapshot(
            figures=figures,
            house_average=_house_average(figures.values()),
            published=published,
            data_up_to=data_up_to,
            source=source,
        )

    def _build_questions(
        self,
        connection: Connection,
        q_fetched: dt.datetime | None,
        attendance_figures: Mapping[int, _Counted],
    ) -> _QuestionsSnapshot:
        held = held_offices(connection)
        figures, data_up_to = _question_figures_with_date(connection, held, attendance_figures)
        loaded = (
            QuestionsSource(
                data_up_to=data_up_to,
                source=Source(credit=CREDIT, url=QUESTIONS_PAGE, fetched_at=q_fetched.astimezone(IST)),
            )
            if data_up_to is not None and q_fetched is not None
            else None
        )
        return _QuestionsSnapshot(
            held=held,
            figures=figures,
            average=questions_house_average(f.questions for f in figures.values()),
            loaded=loaded,
        )

    def attendance(self, connection: Connection) -> _AttendanceSnapshot:
        att_version, att_fetched, att_count, _, _, _ = _source_version(connection, include_questions=False)
        if att_count == 0:
            return self._build_attendance(connection, att_fetched)
        with self._lock:
            if self._att_key == att_version and self._att_value is not None:
                return self._att_value
            built = self._build_attendance(connection, att_fetched)
            self._att_key = att_version
            self._att_value = built
            return built

    def member_snapshots(self, connection: Connection) -> tuple[_AttendanceSnapshot, _QuestionsSnapshot]:
        att_version, att_fetched, att_count, q_version, q_fetched, q_count = _source_version(
            connection, include_questions=True
        )
        if att_count == 0:
            att = self._build_attendance(connection, att_fetched)
            qs = self._build_questions(connection, q_fetched, att.figures)
            return att, qs
        with self._lock:
            if self._att_key == att_version and self._att_value is not None:
                att = self._att_value
            else:
                att = self._build_attendance(connection, att_fetched)
                self._att_key = att_version
                self._att_value = att
            if q_count == 0:
                return att, self._build_questions(connection, q_fetched, att.figures)
            if self._q_key == q_version and self._q_value is not None:
                qs = self._q_value
            else:
                qs = self._build_questions(connection, q_fetched, att.figures)
                self._q_key = q_version
                self._q_value = qs
            return att, qs


def _attendance_figures(connection: Connection) -> dict[int, _Counted]:
    """Every Member's Attendance in the 18th Lok Sabha, by Member id: one count of each
    code over their own time in the House, which runs from their first to their last
    Sitting in the attendance lists."""
    rows = connection.execute(
        _in_this_house(
            select(
                attendance.c.member_id,
                attendance.c.code,
                func.count().label("sittings"),
                func.min(attendance.c.date).label("first_sitting"),
                func.max(attendance.c.date).label("last_sitting"),
            )
        ).group_by(attendance.c.member_id, attendance.c.code)
    ).all()
    by_member: dict[int, list[Any]] = {}
    for row in rows:
        by_member.setdefault(row.member_id, []).append(row)
    return {
        member_id: _Counted(
            attendance=count_attendance({AttendanceCode(row.code): row.sittings for row in codes}),
            time=TimeInHouse(
                first_sitting=min(row.first_sitting for row in codes),
                last_sitting=max(row.last_sitting for row in codes),
            ),
        )
        for member_id, codes in by_member.items()
    }


def _house_average(figures: Collection[_Counted]) -> HouseAverage | None:
    """The House average over the Members the figure applies to: those with any Sitting
    on which the register counts them as signing or not."""
    shares = [f.attendance.share for f in figures]
    average = house_average(shares)
    if average is None:
        return None
    return HouseAverage(share=average, members=sum(share is not None for share in shares))


def _not_required(
    connection: Connection, member_id: int, held: list[HeldOffice], offices: list[Office]
) -> list[NotRequired]:
    """The Sittings a Member was not required to sign, put down to the Offices held then."""
    days = connection.execute(
        select(attendance.c.date).where(
            attendance.c.member_id == member_id, attendance.c.code == AttendanceCode.NOT_REQUIRED
        )
    ).scalars()
    measured = not_required_while(days, held)
    found = [
        NotRequired(office=_matching(offices, n.office), sittings=len(n.sittings)) for n in measured.not_applicable
    ]
    if measured.sittings:
        found.append(NotRequired(office=None, sittings=len(measured.sittings)))
    return found


def _matching(offices: list[Office], held: HeldOffice) -> Office | None:
    return next(
        (
            o
            for o in offices
            if (o.kind, o.level, o.first_date, o.last_date) == (held.kind, held.level, held.first_date, held.last_date)
        ),
        None,
    )


def _published_sittings(connection: Connection, figures: Collection[_Counted]) -> list[dt.date]:
    """The Sittings whose attendance lists are loaded, in date order, given every Member's
    figures. Each is found from the one before in the index of dates, so not every entry is
    read; the Members' times in the House bound the search, as another Lok Sabha's entries
    before or after them would all be passed over one by one."""
    if not figures:
        return []
    first, last = min(f.time.first_sitting for f in figures), max(f.time.last_sitting for f in figures)
    found = select(literal(first, Date).label("date")).cte("found", recursive=True)
    following = (
        select(attendance.c.date)
        .where(attendance.c.date > found.c.date, attendance.c.date <= last, _BY_THIS_HOUSE)
        .order_by(attendance.c.date)
        .limit(1)
        .scalar_subquery()
    )
    found = found.union_all(select(following).where(found.c.date < last))
    return list(connection.execute(select(found.c.date).where(found.c.date.is_not(None)).order_by(found.c.date)).scalars())


def _attendance_source(connection: Connection) -> tuple[dt.date | None, Source | None]:
    """The latest Sitting whose attendance list is loaded ("data up to"), and sansad.in's
    attendance page as the lists were fetched, as of the earliest fetch."""
    data_up_to = connection.execute(
        select(attendance.c.date).where(_BY_THIS_HOUSE).order_by(attendance.c.date.desc()).limit(1)
    ).scalar_one_or_none()
    fetched_at = connection.execute(
        select(func.min(record_source.c.fetched_at)).where(record_source.c.record_type.startswith(ATTENDANCE_SOURCES))
    ).scalar_one()
    if data_up_to is None or fetched_at is None:
        return None, None
    return data_up_to, Source(credit=CREDIT, url=ATTENDANCE_PAGE, fetched_at=fetched_at.astimezone(IST))


def _sitting_attendance(connection: Connection, day: dt.date) -> SittingAttendance | None:
    """A Sitting's attendance list, with each Member's page, if it is loaded and published."""
    source = _source(connection, attendance_source(day))
    rows = connection.execute(
        _in_this_house(
            select(attendance.c.code, member.c.slug, person.c.name, constituency.c.name.label("constituency"))
        )
        .join(person, person.c.mpsno == member.c.mpsno)
        .join(constituency, constituency.c.id == member.c.constituency_id)
        .where(attendance.c.date == day)
    ).all()
    if source is None or not rows:
        return None
    counted = count_attendance(Counter(AttendanceCode(row.code) for row in rows))
    order = list(AttendanceCode)
    return SittingAttendance(
        signed=counted.signed,
        not_signed=counted.sittings - counted.signed,
        not_required=counted.not_required,
        entries=[
            SittingAttendanceEntry(slug=row.slug, name=row.name, constituency=row.constituency, code=row.code)
            for row in sorted(rows, key=lambda row: (order.index(AttendanceCode(row.code)), row.name))
        ],
        source=source,
    )


def _bills_sources(connection: Connection, bills: Sequence[BillBrief]) -> list[Source]:
    """Where a list of Bills comes from: the Bills list of each House whose Bills are in
    it, credited to its Secretariat, as fetched. A list with no Bills in it credits the
    Lok Sabha's, which was read to find none; nothing is credited before the Bills are loaded."""
    loaded = _source(connection, BILLS)
    if loaded is None:
        return []
    houses = {b.house for b in bills} or {House.LOK_SABHA}
    fetched = dict(connection.execute(select(bill.c.house, func.min(bill.c.fetched_at)).group_by(bill.c.house)).all())
    return [
        Source(
            credit=_credit(house), url=BILLS_PAGES[house], fetched_at=fetched.get(house, loaded.fetched_at).astimezone(IST)
        )
        for house in House
        if house in houses
    ]


@dataclass(frozen=True)
class _Tenure:
    """A Member's time in the House for a Constituency, and the day their seat fell vacant
    if their position history publishes one."""

    time: TimeInHouse
    sitting: bool
    vacated_on: dt.date | None
    vacated_source: Source | None


def _vacancies(tenures: Sequence[_Tenure], published: Sequence[dt.date]) -> list[Vacancy]:
    """A Constituency's Vacancies: before its first Member in the attendance lists, between
    one Member and the next, and after a Member who no longer sits. Each starts on the day
    the seat fell vacant, as the outgoing Member's position history publishes it, or else
    at the first Sitting at which no Member sat, and lasts until the next Member's first
    Sitting. A published day that disagrees with the lists (a Member listed after it) is
    kept: it is reported when loading, and the Sittings the Member is listed at are not
    counted as vacant."""
    tenures = sorted(tenures, key=lambda t: t.time.first_sitting)

    def unheld(since: dt.date, until: dt.date | None) -> list[dt.date]:
        return [
            day
            for day in published
            if since <= day
            and (until is None or day < until)
            and not any(t.time.first_sitting <= day <= t.time.last_sitting for t in tenures)
        ]

    vacancies: list[Vacancy] = []
    for outgoing, following in pairwise([None, *tenures, None]):
        if outgoing and outgoing.sitting and following is None:
            continue  # held now
        until = following.time.first_sitting if following else None
        if outgoing and outgoing.vacated_on:
            since, source = outgoing.vacated_on, outgoing.vacated_source
            if until is not None and since >= until:
                continue
        else:
            missed = unheld(outgoing.time.last_sitting + dt.timedelta(days=1) if outgoing else dt.date.min, until)
            if not missed:
                continue
            since, source = missed[0], None
        vacancies.append(Vacancy(since=since, since_source=source, until=until, sittings=len(unheld(since, until))))
    return vacancies


# Starred Questions first, then unstarred: the order of the day's lists.
_BY_TYPE = case({QuestionType.STARRED.value: 0, QuestionType.UNSTARRED.value: 1}, value=question.c.type)


def _questions_source(connection: Connection) -> QuestionsSource | None:
    """The latest Sitting at which loaded Questions were answered ("data up to"), and
    sansad.in's Questions and answers page as the Members' lists were fetched, as of the
    earliest fetch."""
    data_up_to = connection.execute(
        select(func.max(question.c.answer_date)).where(question.c.lok_sabha == LOK_SABHA)
    ).scalar_one()
    fetched_at = connection.execute(
        select(func.min(record_source.c.fetched_at)).where(record_source.c.record_type.startswith(QUESTIONS_SOURCES))
    ).scalar_one()
    if data_up_to is None or fetched_at is None:
        return None
    return QuestionsSource(
        data_up_to=data_up_to, source=Source(credit=CREDIT, url=QUESTIONS_PAGE, fetched_at=fetched_at.astimezone(IST))
    )


def _question_briefs(
    connection: Connection, where: ColumnElement[bool], *order: ColumnElement[Any]
) -> list[QuestionBrief]:
    """The 18th Lok Sabha's Questions that `where` picks, in `order`, each with its Ministry
    and its askers by name."""
    rows = connection.execute(
        select(
            question.c.id,
            question.c.slug,
            question.c.session,
            question.c.type,
            question.c.number,
            question.c.answer_date,
            question.c.subject,
            question.c.ministry_as_given,
            ministry.c.slug.label("ministry_slug"),
            ministry.c.name.label("ministry_name"),
        )
        .outerjoin(ministry, ministry.c.id == question.c.ministry_id)
        .where(question.c.lok_sabha == LOK_SABHA, where)
        .order_by(*order, question.c.id)
    ).all()
    if not rows:
        return []
    # One array parameter: a list of Questions can be longer than a statement's parameters.
    listed = bindparam("listed", [row.id for row in rows], ARRAY(Integer))
    askers: dict[int, list[AskerBrief]] = {}
    for asker in connection.execute(
        select(question_asker.c.question_id, member.c.slug, person.c.name)
        .join(member, member.c.id == question_asker.c.member_id)
        .join(person, person.c.mpsno == member.c.mpsno)
        .where(question_asker.c.question_id == any_(listed))
        .order_by(question_asker.c.question_id, person.c.name)
    ):
        askers.setdefault(asker.question_id, []).append(AskerBrief(slug=asker.slug, name=asker.name))
    return [
        QuestionBrief(
            slug=row.slug,
            session=row.session,
            type=row.type,
            number=row.number,
            answer_date=row.answer_date,
            subject=row.subject,
            ministry=MinistryBrief(slug=row.ministry_slug, name=row.ministry_name) if row.ministry_slug else None,
            ministry_as_given=row.ministry_as_given,
            askers=askers.get(row.id, []),
        )
        for row in rows
    ]


def _question_counts(connection: Connection, where: ColumnElement[bool]) -> QuestionCounts:
    """How many of the 18th Lok Sabha's Questions `where` picks, of each type."""
    counted = dict(
        connection.execute(
            select(question.c.type, func.count())
            .where(question.c.lok_sabha == LOK_SABHA, where)
            .group_by(question.c.type)
        ).all()
    )
    starred, unstarred = counted.get(QuestionType.STARRED, 0), counted.get(QuestionType.UNSTARRED, 0)
    return QuestionCounts(answered=starred + unstarred, starred=starred, unstarred=unstarred)


def _sitting_questions(connection: Connection, day: dt.date) -> SittingQuestions | None:
    """The Questions answered at a Sitting, once Questions are loaded."""
    source = _questions_source(connection)
    if source is None:
        return None
    return SittingQuestions(
        **_question_counts(connection, question.c.answer_date == day).model_dump(),
        **source.model_dump(),
        questions=_question_briefs(connection, question.c.answer_date == day, _BY_TYPE, question.c.number),
    )


def _ministry_questions(connection: Connection, ministry_id: int, session: int | None) -> MinistryQuestions | None:
    """A Ministry's Questions answered in each Session, and the list of one Session's: the
    one asked for, if it answered any in it, or else the latest."""
    source = _questions_source(connection)
    if source is None:
        return None
    sessions = [
        MinistrySession(session=number, answered=count)
        for number, count in connection.execute(
            select(question.c.session, func.count())
            .where(question.c.lok_sabha == LOK_SABHA, question.c.ministry_id == ministry_id)
            .group_by(question.c.session)
            .order_by(question.c.session.desc())
        ).all()
    ]
    answered = [s.session for s in sessions]
    listed = session if session in answered else (answered[0] if answered else None)
    return MinistryQuestions(
        **source.model_dump(),
        sessions=sessions,
        session=listed,
        questions=(
            _question_briefs(
                connection,
                and_(question.c.ministry_id == ministry_id, question.c.session == listed),
                question.c.answer_date.desc(),
                _BY_TYPE,
                question.c.number,
            )
            if listed is not None
            else []
        ),
    )


@dataclass(frozen=True)
class _QuestionsCounted:
    """A Member's Questions, counted over the Sittings they are measured over."""

    questions: Questions
    measured: QuestionsMeasured


def _question_figures(connection: Connection, held: Mapping[int, list[HeldOffice]]) -> dict[int, _QuestionsCounted]:
    """Every Member's Questions in the 18th Lok Sabha, by Member id: those answered in their
    time in the House, less on days they held an Office whose holders ask none, measured
    over the Sittings of that time at which Questions were answered. A Member not yet in
    any attendance list has no time in the House, and no figure. `held` is every Member's
    Offices, from `held_offices`.

    One Member's page needs the whole House's figures for the average, so Postgres totals
    each Member's Questions, and only a Member whose total may include some that do not
    count, because of an Office or their time in the House, is counted day by day."""
    figures, _ = _question_figures_with_date(connection, held)
    return figures


def _question_figures_with_date(
    connection: Connection,
    held: Mapping[int, list[HeldOffice]],
    attendance_figures: Mapping[int, _Counted] | None = None,
) -> tuple[dict[int, _QuestionsCounted], dt.date | None]:
    answered = sorted(
        connection.execute(select(question.c.answer_date).distinct().where(question.c.lok_sabha == LOK_SABHA)).scalars()
    )
    sittings = set(connection.execute(select(sitting.c.date).where(sitting.c.lok_sabha == LOK_SABHA)).scalars())
    if attendance_figures is not None:
        mpsno_by_id = dict(
            connection.execute(
                select(member.c.id, member.c.mpsno).where(member.c.lok_sabha == LOK_SABHA)
            ).all()
        )
        times = [
            (member_id, mpsno_by_id[member_id], counted.time.first_sitting, counted.time.last_sitting)
            for member_id, counted in attendance_figures.items()
            if member_id in mpsno_by_id
        ]
    else:
        times = [
            (row.member_id, row.mpsno, row.first_sitting, row.last_sitting)
            for row in connection.execute(
                _in_this_house(
                    select(
                        attendance.c.member_id,
                        member.c.mpsno,
                        func.min(attendance.c.date).label("first_sitting"),
                        func.max(attendance.c.date).label("last_sitting"),
                    )
                ).group_by(attendance.c.member_id, member.c.mpsno)
            ).all()
        ]
    totals = {
        row.member_id: row
        for row in connection.execute(
            select(
                question_asker.c.member_id,
                func.count().filter(question.c.type == QuestionType.STARRED).label("starred"),
                func.count().filter(question.c.type == QuestionType.UNSTARRED).label("unstarred"),
                func.min(question.c.answer_date).label("first_answer"),
                func.max(question.c.answer_date).label("last_answer"),
            )
            .join(question, question.c.id == question_asker.c.question_id)
            .where(question.c.lok_sabha == LOK_SABHA)
            .group_by(question_asker.c.member_id)
        )
    }
    excluding = {
        mpsno: tuple(o for o in offices if o.kind in QUESTIONS_NOT_WHILE) for mpsno, offices in held.items()
    }
    # The Members whose total may include Questions their figure leaves out.
    partly_counted = {
        member_id
        for member_id, mpsno, first_sitting, last_sitting in times
        if (total := totals.get(member_id))
        and (
            excluding.get(mpsno)
            or total.first_answer < first_sitting
            or total.last_answer > last_sitting
        )
    }
    by_day = _questions_by_day(connection, partly_counted) if partly_counted else {}
    # Most Members share their time in the House, and so what they are measured over.
    measured_over: dict[tuple[dt.date, dt.date, tuple[HeldOffice, ...]], QuestionsMeasured] = {}
    figures = {}
    for member_id, mpsno, first_sitting, last_sitting in times:
        time = (first_sitting, last_sitting, excluding.get(mpsno, ()))
        measured = measured_over.get(time)
        if measured is None:
            days = [day for day in answered if first_sitting <= day <= last_sitting]
            measured = measured_over[time] = questions_measured_over(days, sittings, time[2])
        total = totals.get(member_id)
        if member_id in partly_counted:
            counted = count_questions(by_day.get(member_id, []), measured)
        elif total:
            counted = Questions(total.starred, total.unstarred, len(measured.sittings))
        else:
            counted = Questions(0, 0, len(measured.sittings))
        figures[member_id] = _QuestionsCounted(counted, measured)
    return figures, (answered[-1] if answered else None)


def _questions_by_day(
    connection: Connection, member_ids: Collection[int]
) -> dict[int, list[tuple[dt.date, QuestionType, int]]]:
    """How many Questions of each type each of these Members is named on, by the day answered."""
    asked: dict[int, list[tuple[dt.date, QuestionType, int]]] = {}
    for row in connection.execute(
        select(question_asker.c.member_id, question.c.answer_date, question.c.type, func.count().label("questions"))
        .join(question, question.c.id == question_asker.c.question_id)
        .where(question.c.lok_sabha == LOK_SABHA, question_asker.c.member_id.in_(member_ids))
        .group_by(question_asker.c.member_id, question.c.answer_date, question.c.type)
    ):
        asked.setdefault(row.member_id, []).append((row.answer_date, QuestionType(row.type), row.questions))
    return asked


def _member_questions(
    connection: Connection, member_id: int, mpsno: int, offices: list[Office], snapshot: _QuestionsSnapshot
) -> MemberQuestions | None:
    """A Member's Questions beside the House average, with every Question they are named on."""
    loaded = snapshot.loaded
    counted = snapshot.figures.get(member_id)
    if loaded is None or counted is None:
        return None
    figure, measured = counted.questions, counted.measured
    questions = _question_briefs(
        connection,
        question.c.id.in_(select(question_asker.c.question_id).where(question_asker.c.member_id == member_id)),
        question.c.answer_date.desc(),
        question.c.session.desc(),
        _BY_TYPE,
        question.c.number,
    )
    joint = sum(1 for q in questions if q.answer_date in measured.days and len(q.askers) > 1)
    average = snapshot.average
    source = _source(connection, questions_source(mpsno))
    return MemberQuestions(
        asked=figure.asked,
        starred=figure.starred,
        unstarred=figure.unstarred,
        joint=joint,
        sittings=figure.sittings,
        not_applicable=[
            QuestionsNotApplicable(office=_matching(offices, n.office), sittings=len(n.sittings))
            for n in measured.not_applicable
        ],
        house_average=_questions_average(average, figure.sittings) if figure.sittings else None,
        questions=questions,
        data_up_to=loaded.data_up_to,
        source=(
            Source(credit=CREDIT, url=QUESTIONS_PAGE, fetched_at=source.fetched_at) if source else loaded.source
        ),
    )


def _questions_average(average: tuple[PerSitting, int] | None, sittings: int) -> QuestionsHouseAverage | None:
    """The House average for this many Sittings."""
    if average is None:
        return None
    rate, members = average
    return QuestionsHouseAverage(
        asked=rate.asked * sittings,
        starred=rate.starred * sittings,
        unstarred=rate.unstarred * sittings,
        members=members,
    )
