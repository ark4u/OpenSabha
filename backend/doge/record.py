"""Record rules: the part of a Member's time in the House a figure is measured over,
and the House average beside it (ADR 0002).

Some figures do not apply to some Offices: a Minister asks no Questions, and the
Speaker joins no debates. While a Member holds such an Office, the figure is "not
applicable while <Office>" rather than zero. Every figure in the Record uses these
two functions, naming the kinds of Office it does not apply to, with each Member's
Offices from `held_offices`:

    offices = held_offices(connection).get(mpsno, [])
    measured = measure_over(member_sittings, offices, not_while={OfficeKind.MINISTER})
    signed = count(s for s in measured.sittings if ...)   # only the Sittings it applies to
    shown_as = measured.not_applicable                    # "not applicable while ..."

    house_average([figure_or_none_for_each_member])       # None is left out

Attendance is the one figure whose Sittings are not chosen by Office: the register
marks a Member "not required to sign" (NR) on each Sitting it does not apply to, and
those codes decide it. Offices only name why: `not_required_while` puts each NR Sitting
down to the Office held on it.
"""

from __future__ import annotations

import heapq
from collections import Counter
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from statistics import fmean

from sqlalchemy import Connection, select

from doge.db import office, person
from doge.offices import MinisterLevel, OfficeKind
from doge.sansad import AttendanceCode, QuestionType


@dataclass(frozen=True)
class HeldOffice:
    """An Office a Person held, from its first day to its last, or with no last day while
    `last_date` is None.

    An Office whose end is not published (the office table's `end_not_published`:
    Dharmendra Pradhan's Education Office, open in his history though the Council of
    Ministers list no longer names him) has no last day either. No end date is guessed, so
    it covers every day from its first, as one still held does: a figure that must not
    count such an Office past its real end should rely on something else, as Attendance
    relies on the register's own codes."""

    kind: OfficeKind
    level: MinisterLevel | None
    first_date: date
    last_date: date | None

    def covers(self, day: date) -> bool:
        return self.first_date <= day and (self.last_date is None or day <= self.last_date)


def held_offices(connection: Connection) -> dict[int, list[HeldOffice]]:
    """The Offices loaded for each Member of the Lok Sabha, by their Lok Sabha number,
    earliest first. A Member who holds none is not in it."""
    rows = connection.execute(
        select(person.c.mpsno, office.c.kind, office.c.level, office.c.first_date, office.c.last_date)
        .select_from(office)
        .join(person, person.c.id == office.c.person_id)
        .where(person.c.mpsno.is_not(None))
        .order_by(person.c.mpsno, office.c.first_date, office.c.kind)
    )
    held: dict[int, list[HeldOffice]] = {}
    for row in rows:
        level = MinisterLevel(row.level) if row.level else None
        held.setdefault(row.mpsno, []).append(HeldOffice(OfficeKind(row.kind), level, row.first_date, row.last_date))
    return held


@dataclass(frozen=True)
class NotApplicable:
    """Sittings a figure is not measured over, because of the Office held on them."""

    office: HeldOffice
    sittings: tuple[date, ...]


@dataclass(frozen=True)
class Measured:
    """The Sittings a figure is measured over, and those it is not, by Office."""

    sittings: tuple[date, ...]
    not_applicable: tuple[NotApplicable, ...]

    @property
    def applies(self) -> bool:
        """False when the figure applies on none of the Member's Sittings: it is then
        shown only as "not applicable while ..." and left out of the House average."""
        return bool(self.sittings)


def measure_over(
    sittings: Iterable[date], offices: Iterable[HeldOffice], not_while: Collection[OfficeKind]
) -> Measured:
    """Splits a Member's Sittings into those a figure applies to and those it does not,
    because on them the Member held an Office of a kind in `not_while`. A Sitting
    covered by more than one such Office is put down to the one held first."""
    excluding = sorted(
        (o for o in offices if o.kind in not_while and (o.last_date is None or o.last_date >= o.first_date)),
        key=lambda o: (o.first_date, o.kind),
    )
    ordered_days = sorted(set(sittings))
    if not excluding:
        return Measured(tuple(ordered_days), ())
    applies: list[date] = []
    left_out: dict[HeldOffice, list[date]] = {}
    # Min-heap of indices into `excluding` started on or before `day`, so active[0] is the one held first.
    active: list[int] = []
    next_office = 0
    num_offices = len(excluding)
    for day in ordered_days:
        while next_office < num_offices and excluding[next_office].first_date <= day:
            office = excluding[next_office]
            if office.last_date is None:
                heapq.heappush(active, next_office)
                # Later offices started no earlier and have higher indices, so this one always wins once active.
                next_office = num_offices
                break
            if office.last_date >= day:
                heapq.heappush(active, next_office)
            next_office += 1
        while active and (last := excluding[active[0]].last_date) is not None and last < day:
            heapq.heappop(active)
        if active:
            left_out.setdefault(excluding[active[0]], []).append(day)
        else:
            applies.append(day)
    return Measured(
        tuple(applies), tuple(NotApplicable(office, tuple(days)) for office, days in left_out.items())
    )


def house_average(figures: Iterable[float | None]) -> float | None:
    """The average of a figure over the Members it applies to, each figure measured over
    that Member's own Sittings where it applies. None stands for a Member it does not
    apply to at all, who is left out; with no such Members there is no average."""
    applicable = [figure for figure in figures if figure is not None]
    return fmean(applicable) if applicable else None


# The register's codes that count as signing it: on paper, by the app, both, and "present
# but forgot to sign". NS counts as not signed. NR ("not required") is in neither number.
SIGNED = frozenset(
    {
        AttendanceCode.SIGNED,
        AttendanceCode.SIGNED_BY_APP,
        AttendanceCode.SIGNED_BOTH_WAYS,
        AttendanceCode.PRESENT_BUT_FORGOT_TO_SIGN,
    }
)
NOT_SIGNED = frozenset({AttendanceCode.NOT_SIGNED})


@dataclass(frozen=True)
class Attendance:
    """A Member's Attendance over their own time in the House: they signed the register
    on `signed` of `sittings` Sittings. The `not_required` Sittings are in neither number."""

    signed: int
    sittings: int
    not_required: int

    @property
    def share(self) -> float | None:
        """The part of their Sittings on which they signed; None when the figure applies
        on none of them, so that it is left out of the House average."""
        return self.signed / self.sittings if self.sittings else None


def count_attendance(codes: Mapping[AttendanceCode, int]) -> Attendance:
    """A Member's Attendance from how many of their Sittings carry each code."""
    signed = sum(count for code, count in codes.items() if code in SIGNED)
    not_signed = sum(count for code, count in codes.items() if code in NOT_SIGNED)
    return Attendance(signed, signed + not_signed, codes.get(AttendanceCode.NOT_REQUIRED, 0))


def not_required_while(days: Iterable[date], offices: Iterable[HeldOffice]) -> Measured:
    """Puts each Sitting on which a Member was not required to sign down to the Office
    they held that day, so the figure can say "not applicable while <Office>". Any
    Office counts: by practice Ministers, the Speaker, the Deputy Speaker and the Leader
    of the Opposition do not sign. The result's `sittings` are the days no loaded
    Office explains."""
    return measure_over(days, offices, not_while=frozenset(OfficeKind))


# The Offices whose holders ask no Questions: a Minister answers them (ADR 0002), and the
# Speaker presides and by convention asks none. While a Member holds one, Questions are
# "not applicable". The maintainer decided this on #8. It differs from Attendance, where
# the register's codes count as given, the Speaker's included; the Leader of the
# Opposition asks Questions, and counts.
QUESTIONS_NOT_WHILE = frozenset({OfficeKind.MINISTER, OfficeKind.SPEAKER})


@dataclass(frozen=True)
class Questions:
    """The Questions a Member asked, a joint Question counting for each of its askers, and
    the `sittings` Sittings the figure is measured over."""

    starred: int
    unstarred: int
    sittings: int

    @property
    def asked(self) -> int:
        return self.starred + self.unstarred

    @property
    def per_sitting(self) -> PerSitting | None:
        """Each number for one Sitting, so that Members with different times in the House
        can be averaged; None when the figure applies on none of their Sittings, so that
        it is left out of the House average."""
        if not self.sittings:
            return None
        return PerSitting(self.starred / self.sittings, self.unstarred / self.sittings)


@dataclass(frozen=True)
class PerSitting:
    """Questions asked per Sitting: starred, unstarred and both."""

    starred: float
    unstarred: float

    @property
    def asked(self) -> float:
        return self.starred + self.unstarred


@dataclass(frozen=True)
class QuestionsMeasured(Measured):
    """What a Member's Questions are counted over. `sittings`: the Sittings of their time in
    the House at which Questions were answered, less those on which they held an Office
    whose holders ask none (`not_applicable`); the figure is per one of these. `days`:
    every day of their time in the House on which Questions were answered, less the same.
    The two differ where sansad.in dates a day's answers to a day that is not a Sitting:
    those Questions count, but the day is not a Sitting."""

    days: frozenset[date]


def questions_measured_over(
    answered: Iterable[date], sittings: Collection[date], offices: Collection[HeldOffice]
) -> QuestionsMeasured:
    """Measures a Member's Questions over `answered`, the days of their time in the House on
    which Questions were answered. A Sitting without Questions, such as the first Session's,
    or one whose answers are not published yet, counts against no one."""
    over = measure_over(answered, offices, QUESTIONS_NOT_WHILE)
    at_sittings = set(sittings)
    left_out = (
        NotApplicable(n.office, tuple(day for day in n.sittings if day in at_sittings)) for n in over.not_applicable
    )
    return QuestionsMeasured(
        tuple(day for day in over.sittings if day in at_sittings),
        tuple(n for n in left_out if n.sittings),
        frozenset(over.sittings),
    )


def count_questions(asked: Iterable[tuple[date, QuestionType, int]], measured: QuestionsMeasured) -> Questions:
    """A Member's Questions, from how many of each type they are named on that were answered
    on each day: those of the days they are measured over."""
    counted: Counter[QuestionType] = Counter()
    for day, kind, questions in asked:
        if day in measured.days:
            counted[kind] += questions
    return Questions(counted[QuestionType.STARRED], counted[QuestionType.UNSTARRED], len(measured.sittings))


def questions_house_average(figures: Iterable[Questions]) -> tuple[PerSitting, int] | None:
    """The House average of Questions per Sitting, over the Members the figure applies to,
    each measured over their own Sittings, and how many Members that is."""
    rates = [rate for f in figures if (rate := f.per_sitting) is not None]
    starred, unstarred = house_average(r.starred for r in rates), house_average(r.unstarred for r in rates)
    if starred is None or unstarred is None:
        return None
    return PerSitting(starred, unstarred), len(rates)
