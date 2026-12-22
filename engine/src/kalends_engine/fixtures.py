"""Running a pack's fixtures and the coverage rule for export (REQ-DE-057, REQ-DE-058).

Pure over a parsed ``Pack``: a failure is a result, never an exception, so one bad
fixture does not hide the others (engine spec §4.3).
"""

from __future__ import annotations

import calendar as _calendar
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date

from kalends_engine.dates import OfficeCalendar, Rolling
from kalends_engine.pack import Case, Fixture, Pack
from kalends_engine.rules import Computed, Rule, Skipped, Unit, Window


@dataclass(frozen=True)
class FixtureResult:
    index: int
    rule: str
    version: int
    passed: bool
    detail: str = ""


@dataclass(frozen=True)
class Gap:
    rule: str
    version: int
    case: str


class NotExportable(ValueError):
    """A rule version lacks the fixtures that cover its awkward cases."""

    def __init__(self, gaps: list[Gap]):
        self.gaps = gaps
        super().__init__(
            "not exportable: " + "; ".join(f"{g.rule} v{g.version} lacks {g.case}" for g in gaps)
        )


LEAP_DAY = "a leap day"
MONTH_END = "a month-end anchor"
ROLL = "a non-working-day roll"
PRESUMPTION = "a computed presumption"


def _calendars(pack: Pack, extra: Mapping[str, OfficeCalendar] | None) -> dict[str, OfficeCalendar]:
    # The pack's own calendars win: a caller's never replaces one of the same name.
    return {**(extra or {}), **{c.name: c for c in pack.calendars}}


def _find(pack: Pack, fixture: Fixture) -> Rule | None:
    for rule in pack.rules:
        if rule.id == fixture.rule and rule.version == fixture.version:
            return rule
    return None


def _check(fixture: Fixture | Case, got: Computed | Window | Skipped) -> str:
    """Return why the result does not match the fixture, or nothing."""
    expected = fixture.expected
    if expected.skipped:
        return "" if isinstance(got, Skipped) else f"expected skipped, got {type(got).__name__}"
    if expected.opens is not None:
        if not isinstance(got, Window):
            return f"expected a window, got {type(got).__name__}"
        if got.opens != expected.opens:
            return f"expected opens {expected.opens}, got {got.opens}"
        if expected.closes is not None and got.closes != expected.closes:
            return f"expected closes {expected.closes}, got {got.closes}"
        return ""
    if not isinstance(got, Computed):
        return f"expected a point, got {type(got).__name__}"
    if expected.nominal is not None and got.nominal != expected.nominal:
        return f"expected nominal {expected.nominal}, got {got.nominal}"
    if expected.due is not None and got.due != expected.due:
        return f"expected due {expected.due}, got {got.due}"
    return ""


def run_fixtures(
    pack: Pack, calendars: Mapping[str, OfficeCalendar] | None = None
) -> list[FixtureResult]:
    """Evaluate every fixture of the pack against its rule, in order."""
    known = _calendars(pack, calendars)
    results = []
    for index, fixture in enumerate(pack.fixtures):
        rule = _find(pack, fixture)
        if rule is None:
            detail = "no such rule version in the pack"
        elif rule.calendar not in known:
            detail = f"calendar {rule.calendar!r} is not supplied"
        else:
            try:
                detail = _check(
                    fixture, rule.evaluate(fixture.anchor, known[rule.calendar], fixture.facts)
                )
            except ValueError as error:
                detail = f"{type(error).__name__}: {error}"
        results.append(FixtureResult(index, fixture.rule, fixture.version, not detail, detail))
    return results


def judge_case(rule: Rule, calendar: OfficeCalendar | None, case: Case) -> str:
    """Why ``rule`` does not give the case's expected result, or nothing if it does. A
    refusal, a missing fact or an absent calendar is a reason, never an exception
    (engine spec §5.2, REQ-DE-081)."""
    if calendar is None:
        return f"calendar {rule.calendar!r} has not been recorded"
    try:
        return _check(case, rule.evaluate(case.anchor, calendar, case.facts))
    except ValueError as error:
        return f"{type(error).__name__}: {error}"


def _is_leap_day(day: date | None) -> bool:
    return day is not None and day.month == 2 and day.day == 29


def coverage_gaps(pack: Pack, calendars: Mapping[str, OfficeCalendar] | None = None) -> list[Gap]:
    """Every applicable case no passing fixture of a rule version states."""
    passing: dict[tuple[str, int], list[Fixture]] = {}
    for fixture, result in zip(pack.fixtures, run_fixtures(pack, calendars), strict=True):
        if result.passed:
            passing.setdefault((fixture.rule, fixture.version), []).append(fixture)
    gaps = []
    for rule in pack.rules:
        fixtures = passing.get((rule.id, rule.version), [])
        # A skipped fixture computes no date, so it covers no case of the arithmetic.
        computed = [f for f in fixtures if not f.expected.skipped]
        covered = {
            LEAP_DAY: any(
                any(
                    _is_leap_day(d)
                    for d in (f.anchor, f.expected.nominal, f.expected.due, f.expected.opens)
                )
                for f in computed
            ),
            MONTH_END: any(
                f.anchor.day == _calendar.monthrange(f.anchor.year, f.anchor.month)[1]
                for f in computed
            ),
            ROLL: any(
                f.expected.due is not None
                and f.expected.nominal is not None
                and f.expected.due != f.expected.nominal
                for f in fixtures
            ),
            PRESUMPTION: bool(computed),
        }
        applies = {
            LEAP_DAY: True,
            MONTH_END: rule.offset.unit is not Unit.DAYS,
            ROLL: rule.rolling is not Rolling.NONE and rule.window is None,
            PRESUMPTION: rule.presumption is not None,
        }
        gaps.extend(
            Gap(rule.id, rule.version, case)
            for case in covered
            if applies[case] and not covered[case]
        )
    return gaps


def check_exportable(pack: Pack, calendars: Mapping[str, OfficeCalendar] | None = None) -> None:
    """Refuse a pack with any coverage gap, naming every one (engine spec §4.3)."""
    gaps = coverage_gaps(pack, calendars)
    if gaps:
        raise NotExportable(gaps)
