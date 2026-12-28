"""The "not applicable while <Office>" rule every figure of the Record uses: the Sittings
a figure is measured over, and the House average beside it."""

from __future__ import annotations

import random
from datetime import date, timedelta

from doge.offices import MinisterLevel, OfficeKind
from doge.record import HeldOffice, Measured, NotApplicable, house_average, measure_over

SITTINGS = [date(2024, 6, 24), date(2024, 7, 22), date(2025, 2, 3), date(2025, 7, 21), date(2025, 12, 1)]
MINISTER_SINCE_2025 = HeldOffice(OfficeKind.MINISTER, MinisterLevel.MINISTER_OF_STATE, date(2025, 1, 15), None)


def test_a_member_who_becomes_a_minister_partway_is_measured_only_before() -> None:
    measured = measure_over(SITTINGS, [MINISTER_SINCE_2025], not_while={OfficeKind.MINISTER})

    assert measured.sittings == (date(2024, 6, 24), date(2024, 7, 22))
    assert measured.not_applicable == (NotApplicable(MINISTER_SINCE_2025, tuple(SITTINGS[2:])),)
    assert measured.applies


def test_an_office_that_ends_makes_the_figure_apply_again() -> None:
    minister = HeldOffice(OfficeKind.MINISTER, MinisterLevel.CABINET_MINISTER, date(2024, 6, 9), date(2025, 3, 1))

    measured = measure_over(SITTINGS, [minister], not_while={OfficeKind.MINISTER})

    assert measured.sittings == (date(2025, 7, 21), date(2025, 12, 1))
    assert measured.not_applicable == (NotApplicable(minister, (date(2024, 6, 24), date(2024, 7, 22), date(2025, 2, 3))),)


def test_an_office_of_another_kind_changes_nothing() -> None:
    measured = measure_over(SITTINGS, [MINISTER_SINCE_2025], not_while={OfficeKind.SPEAKER})

    assert measured.sittings == tuple(SITTINGS)
    assert measured.not_applicable == ()


def test_a_sitting_under_two_offices_is_put_down_to_the_one_held_first() -> None:
    speaker = HeldOffice(OfficeKind.SPEAKER, None, date(2024, 6, 26), None)

    measured = measure_over(
        SITTINGS, [MINISTER_SINCE_2025, speaker], not_while={OfficeKind.MINISTER, OfficeKind.SPEAKER}
    )

    assert measured.sittings == (date(2024, 6, 24),)
    assert measured.not_applicable == (NotApplicable(speaker, tuple(SITTINGS[1:])),)


def test_a_figure_that_never_applies_is_left_out_of_the_house_average() -> None:
    always = HeldOffice(OfficeKind.MINISTER, MinisterLevel.PRIME_MINISTER, date(2024, 6, 9), None)
    measured = measure_over(SITTINGS, [always], not_while={OfficeKind.MINISTER})

    assert not measured.applies
    # Not zero: the Prime Minister's figure is "not applicable", so the average is of the others.
    assert house_average([0.5, None, 1.0]) == 0.75
    assert house_average([None, None]) is None


def test_measure_over_matches_reference_on_overlaps_open_ends_and_unsorted_inputs() -> None:
    def reference(
        sittings: list[date], offices: list[HeldOffice], not_while: set[OfficeKind]
    ) -> Measured:
        excluding = sorted((o for o in offices if o.kind in not_while), key=lambda o: (o.first_date, o.kind))
        applies: list[date] = []
        left_out: dict[HeldOffice, list[date]] = {}
        for day in sorted(set(sittings)):
            office = next((o for o in excluding if o.covers(day)), None)
            if office is None:
                applies.append(day)
            else:
                left_out.setdefault(office, []).append(day)
        return Measured(
            tuple(applies), tuple(NotApplicable(office, tuple(days)) for office, days in left_out.items())
        )

    base = date(2024, 6, 1)
    # Hand-crafted edge cases: adjacent boundaries, nested/overlapping intervals, same-day ties,
    # an open-ended office before and after closed ones, and an inverted interval.
    crafted_sittings = [base + timedelta(days=d) for d in (12, 0, 5, 5, 1, 2, 3, 4, 6, 7, 8, 9, 10, 11, 20)]
    crafted_offices = [
        HeldOffice(OfficeKind.SPEAKER, None, base + timedelta(days=5), base + timedelta(days=7)),
        HeldOffice(OfficeKind.MINISTER, MinisterLevel.CABINET_MINISTER, base + timedelta(days=2), base + timedelta(days=6)),
        HeldOffice(OfficeKind.MINISTER, MinisterLevel.MINISTER_OF_STATE, base + timedelta(days=2), base + timedelta(days=4)),
        HeldOffice(OfficeKind.MINISTER, MinisterLevel.PRIME_MINISTER, base + timedelta(days=10), None),
        HeldOffice(OfficeKind.SPEAKER, None, base + timedelta(days=8), base + timedelta(days=10)),
        HeldOffice(OfficeKind.MINISTER, MinisterLevel.CABINET_MINISTER, base + timedelta(days=6), base + timedelta(days=2)),
        HeldOffice(OfficeKind.DEPUTY_SPEAKER, None, base + timedelta(days=1), None),
    ]
    all_kinds = set(OfficeKind)
    assert measure_over(crafted_sittings, crafted_offices, {OfficeKind.MINISTER, OfficeKind.SPEAKER}) == reference(
        crafted_sittings, crafted_offices, {OfficeKind.MINISTER, OfficeKind.SPEAKER}
    )
    assert measure_over(crafted_sittings, crafted_offices, all_kinds) == reference(
        crafted_sittings, crafted_offices, all_kinds
    )
    assert measure_over([], crafted_offices, all_kinds) == Measured((), ())
    assert measure_over(crafted_sittings, [], all_kinds) == Measured(tuple(sorted(set(crafted_sittings))), ())

    # Randomized parity across 200 trials with unsorted inputs, duplicates, overlaps, and open ends.
    rng = random.Random(0)
    kinds = list(OfficeKind)
    levels = [None, *MinisterLevel]
    for _ in range(200):
        n_sittings = rng.randint(0, 40)
        n_offices = rng.randint(0, 20)
        sittings = [base + timedelta(days=rng.randint(0, 30)) for _ in range(n_sittings)]
        offices = []
        for _ in range(n_offices):
            first = base + timedelta(days=rng.randint(0, 30))
            mode = rng.random()
            if mode < 0.25:
                last: date | None = None
            elif mode < 0.35:
                last = first - timedelta(days=rng.randint(1, 5))
            else:
                last = first + timedelta(days=rng.randint(0, 15))
            offices.append(HeldOffice(rng.choice(kinds), rng.choice(levels), first, last))
        not_while = {k for k in kinds if rng.random() < 0.6}
        assert measure_over(sittings, offices, not_while) == reference(sittings, offices, not_while)
