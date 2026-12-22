"""Engine date arithmetic. Verifies engine spec §3, §3.1; Kalends REQ-DE-003, REQ-DE-004."""

from datetime import date

import pytest

from kalends_engine.dates import (
    CalendarMismatch,
    Closure,
    EndOfMonth,
    MissingConvention,
    OfficeCalendar,
    Rolling,
    add_months,
    add_years,
    roll,
)


@pytest.mark.parametrize(
    "anchor, months, convention, expected",
    [
        (date(2025, 1, 31), 1, EndOfMonth.CLAMP, date(2025, 2, 28)),
        (date(2025, 1, 31), 1, EndOfMonth.OVERFLOW, date(2025, 3, 3)),
        (date(2024, 1, 31), 1, EndOfMonth.CLAMP, date(2024, 2, 29)),
        (date(2024, 1, 31), 1, EndOfMonth.OVERFLOW, date(2024, 3, 2)),
        (date(2025, 1, 30), 1, EndOfMonth.OVERFLOW, date(2025, 3, 2)),
        (date(2025, 3, 31), 1, EndOfMonth.CLAMP, date(2025, 4, 30)),
        (date(2025, 3, 15), 1, EndOfMonth.OVERFLOW, date(2025, 4, 15)),
        (date(2025, 11, 30), 3, EndOfMonth.CLAMP, date(2026, 2, 28)),
        (date(2025, 1, 31), -2, EndOfMonth.CLAMP, date(2024, 11, 30)),
        (date(2025, 12, 31), 1, EndOfMonth.CLAMP, date(2026, 1, 31)),
        (date(2025, 1, 31), 1, EndOfMonth.END_OF_MONTH, date(2025, 2, 28)),
        (date(2024, 1, 31), 1, EndOfMonth.END_OF_MONTH, date(2024, 2, 29)),
        (date(2025, 1, 15), 12, EndOfMonth.END_OF_MONTH, date(2026, 1, 31)),
        (date(2025, 1, 15), 12, EndOfMonth.CLAMP, date(2026, 1, 15)),
        (date(2025, 6, 1), 0, EndOfMonth.END_OF_MONTH, date(2025, 6, 30)),
        (date(2025, 3, 31), -1, EndOfMonth.END_OF_MONTH, date(2025, 2, 28)),
        (date(2025, 11, 20), 3, EndOfMonth.END_OF_MONTH, date(2026, 2, 28)),
    ],
)
def test_month_arithmetic_per_convention(anchor, months, convention, expected):  # REQ-DE-003
    assert add_months(anchor, months, convention) == expected


def test_rule_without_a_convention_is_rejected():  # REQ-DE-003
    with pytest.raises(MissingConvention):
        add_months(date(2025, 1, 31), 1, None)
    with pytest.raises(MissingConvention):
        add_years(date(2025, 1, 31), 1, None)


def test_leap_day_follows_the_convention():  # REQ-DE-003
    leap = date(2024, 2, 29)
    assert add_years(leap, 1, EndOfMonth.CLAMP) == date(2025, 2, 28)
    assert add_years(leap, 1, EndOfMonth.OVERFLOW) == date(2025, 3, 1)
    assert add_years(leap, 4, EndOfMonth.CLAMP) == date(2028, 2, 29)
    assert add_years(leap, 1, EndOfMonth.END_OF_MONTH) == date(2025, 2, 28)
    assert add_years(date(2024, 2, 10), 4, EndOfMonth.END_OF_MONTH) == date(2028, 2, 29)


def test_convention_set_is_closed():  # REQ-DE-003
    assert {c.value for c in EndOfMonth} == {"clamp", "overflow", "end_of_month"}
    with pytest.raises(MissingConvention):
        add_months(date(2025, 1, 31), 1, "end_of_month")  # a bare string is not a convention


CAL = OfficeCalendar(
    name="XX",
    holidays=frozenset({date(2025, 5, 1)}),  # a Thursday
    closures=(Closure(date(2025, 8, 11), date(2025, 8, 14), "force majeure"),),
)


def test_weekend_rolls_forward_and_backward():  # REQ-DE-004
    saturday = date(2025, 6, 7)
    assert roll(saturday, CAL, Rolling.FORWARD) == date(2025, 6, 9)
    assert roll(saturday, CAL, Rolling.BACKWARD) == date(2025, 6, 6)
    assert roll(saturday, CAL, Rolling.NONE) == saturday


def test_working_day_does_not_move():  # REQ-DE-004
    assert roll(date(2025, 6, 4), CAL, Rolling.FORWARD) == date(2025, 6, 4)


def test_holiday_then_weekend_rolls_past_both():  # REQ-DE-004
    assert roll(date(2025, 5, 1), CAL, Rolling.FORWARD) == date(2025, 5, 2)
    assert roll(date(2025, 5, 1), CAL, Rolling.BACKWARD) == date(2025, 4, 30)


def test_multi_day_closure_rolls_past_its_last_day():  # REQ-DE-004
    # 11-14 Aug 2025 (Mon-Thu) closed, 15 Aug is a Friday.
    assert roll(date(2025, 8, 12), CAL, Rolling.FORWARD) == date(2025, 8, 15)
    assert roll(date(2025, 8, 13), CAL, Rolling.BACKWARD) == date(2025, 8, 8)


def test_rolling_only_against_the_named_calendar():  # REQ-DE-004
    assert roll(date(2025, 6, 7), CAL, Rolling.FORWARD, named="XX") == date(2025, 6, 9)
    with pytest.raises(CalendarMismatch):
        roll(date(2025, 6, 7), CAL, Rolling.FORWARD, named="YY")


def test_a_calendar_without_working_days_terminates():  # REQ-DE-004
    closed = OfficeCalendar(name="Z", weekend=frozenset(range(7)))
    with pytest.raises(ValueError):
        roll(date(2025, 6, 7), closed, Rolling.FORWARD)
