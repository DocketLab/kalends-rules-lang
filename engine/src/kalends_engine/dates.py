"""Date arithmetic for the rules engine (REQ-DE-003, REQ-DE-004).

Pure functions over ``datetime.date``. Nothing here knows a jurisdiction or a
legal period: a rule supplies the offset, the convention and the calendar.
"""

from __future__ import annotations

import calendar as _calendar
from dataclasses import dataclass
from datetime import date, timedelta
from enum import Enum


class EndOfMonth(Enum):
    """What month arithmetic does when the target month is too short (REQ-DE-003)."""

    CLAMP = "clamp"  # 31 Jan + 1 month -> last day of February
    OVERFLOW = "overflow"  # 31 Jan + 1 month -> the excess days carry into March
    END_OF_MONTH = "end_of_month"  # the anchor's day is ignored: last day of the target month


class Rolling(Enum):
    """How a due date on a non-working day moves (REQ-DE-004)."""

    FORWARD = "forward"
    BACKWARD = "backward"
    NONE = "none"


class MissingConvention(ValueError):
    """A rule used month or year arithmetic without declaring a convention."""


class CalendarMismatch(ValueError):
    """A rule was rolled against a calendar other than the one it names."""


def add_months(anchor: date, months: int, convention: EndOfMonth | None) -> date:
    """Add calendar months to ``anchor`` under an explicit end-of-month convention.

    A missing or unknown convention is rejected, never defaulted: the conventions
    disagree on a fatal date, so the choice belongs to the rule.
    """
    if not isinstance(convention, EndOfMonth):
        raise MissingConvention(
            "month arithmetic requires an explicit end-of-month convention "
            f"(one of {', '.join(c.value for c in EndOfMonth)}), got {convention!r}"
        )
    index = anchor.year * 12 + (anchor.month - 1) + months
    year, month = divmod(index, 12)
    month += 1
    last = _calendar.monthrange(year, month)[1]
    if convention is EndOfMonth.END_OF_MONTH:
        return date(year, month, last)
    if anchor.day <= last:
        return date(year, month, anchor.day)
    if convention is EndOfMonth.CLAMP:
        return date(year, month, last)
    return date(year, month, last) + timedelta(days=anchor.day - last)


def add_years(anchor: date, years: int, convention: EndOfMonth | None) -> date:
    """Add years as twelve months each, so 29 February follows the same convention."""
    return add_months(anchor, 12 * years, convention)


@dataclass(frozen=True)
class Closure:
    """An inclusive run of days on which an office is closed or time is extended.

    Used for multi-day closures and force-majeure extensions alike: in both the
    days do not count as working days for rolling.
    """

    first: date
    last: date
    reason: str = ""

    def __post_init__(self) -> None:
        if self.last < self.first:
            raise ValueError("a closure cannot end before it starts")

    def covers(self, day: date) -> bool:
        return self.first <= day <= self.last


@dataclass(frozen=True)
class OfficeCalendar:
    """A named office calendar: weekend weekdays, single holidays and closures."""

    name: str
    weekend: frozenset[int] = frozenset({5, 6})  # Monday is 0
    holidays: frozenset[date] = frozenset()
    closures: tuple[Closure, ...] = ()

    def is_working_day(self, day: date) -> bool:
        if day.weekday() in self.weekend or day in self.holidays:
            return False
        return not any(closure.covers(day) for closure in self.closures)


def roll(
    due: date, calendar: OfficeCalendar, rolling: Rolling, *, named: str | None = None
) -> date:
    """Move ``due`` off a non-working day of ``calendar``.

    ``named`` is the calendar the rule declares; when given it must equal the
    calendar's name, so a rule is never rolled against another office's days.
    """
    if named is not None and named != calendar.name:
        raise CalendarMismatch(f"rule names calendar {named!r}, got {calendar.name!r}")
    if rolling is Rolling.NONE:
        return due
    step = timedelta(days=1 if rolling is Rolling.FORWARD else -1)
    # A calendar with no working day at all would never terminate.
    for _ in range(366):
        if calendar.is_working_day(due):
            return due
        due += step
    raise ValueError(f"calendar {calendar.name!r} has no working day within a year of the date")
