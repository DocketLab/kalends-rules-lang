"""The rule value and its computation (REQ-DE-044..052, REQ-DE-100..103).

A rule is immutable and refused at construction when incomplete. It names no
jurisdiction's law itself: every figure in it comes from a pack that a
practitioner has verified (engine spec §3.1).
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from enum import Enum

from kalends_engine.dates import (
    CalendarMismatch,
    EndOfMonth,
    OfficeCalendar,
    Rolling,
    add_months,
    roll,
)
from kalends_engine.expressions import (
    ExpressionError,
    Unstated,
    compile_expression,
)
from kalends_engine.expressions import (
    evaluate as evaluate_expression,
)


class RuleError(ValueError):
    """A rule is incomplete or holds a value outside its closed set."""


class BeforeEffective(ValueError):
    """The anchor falls before the rule's effective date."""


class DateOutOfRange(ValueError):
    """A period leads outside the dates that can be written."""


class MissingFact(ValueError):
    """The facts do not state something the rule needs; a branch is never guessed."""


class WindowError(ValueError):
    """A window was asked for as a point, a point as a window, or closes before it opens."""


class ChainError(ValueError):
    """A set of rules names a missing parent or contains a cycle of parents."""


class Unit(Enum):
    DAYS = "days"
    MONTHS = "months"
    YEARS = "years"


class Criticality(Enum):
    FATAL = "fatal"
    IMPORTANT = "important"
    ROUTINE = "routine"


class Responsible(Enum):
    RESPONSIBLE_ATTORNEY = "responsible_attorney"
    RESPONSIBLE_PARALEGAL = "responsible_paralegal"
    TEAM_MEMBER = "team_member"


@dataclass(frozen=True)
class Offset:
    """A whole number of days, months or years, negative to count back."""

    amount: int
    unit: Unit
    convention: EndOfMonth | None = None

    def __post_init__(self) -> None:
        if isinstance(self.amount, bool) or not isinstance(self.amount, int):
            raise RuleError(f"an offset amount is a whole number, got {self.amount!r}")
        if not isinstance(self.unit, Unit):
            raise RuleError(f"offset unit {self.unit!r} is outside the set")
        if self.unit is Unit.DAYS:
            if self.convention is not None:
                raise RuleError("a day offset carries no end-of-month convention")
        elif not isinstance(self.convention, EndOfMonth):
            raise RuleError(
                f"a {self.unit.value} offset requires an end-of-month convention, "
                f"got {self.convention!r}"
            )

    def apply(self, anchor: date) -> date:
        if self.unit is Unit.DAYS:
            return anchor + timedelta(days=self.amount)
        months = self.amount * (12 if self.unit is Unit.YEARS else 1)
        return add_months(anchor, months, self.convention)


class Counting(Enum):
    CALENDAR = "calendar"
    WORKING = "working"


@dataclass(frozen=True)
class Presumption:
    """Days presumed to pass between a notification and its receipt (engine spec §3.2)."""

    days: int
    counting: Counting

    def __post_init__(self) -> None:
        if isinstance(self.days, bool) or not isinstance(self.days, int) or self.days < 1:
            raise RuleError(f"a presumption is at least one whole day, got {self.days!r}")
        if not isinstance(self.counting, Counting):
            raise RuleError(f"presumption counting {self.counting!r} is outside the set")

    def apply(self, anchor: date, calendar: OfficeCalendar) -> date:
        if self.counting is Counting.CALENDAR:
            return anchor + timedelta(days=self.days)
        # Holidays and closures end, so only a weekend of every weekday leaves no working day.
        if all(weekday in calendar.weekend for weekday in range(7)):
            raise ValueError(f"calendar {calendar.name!r} has no working day to count")
        if self.days > (date.max - anchor).days:
            raise OverflowError  # no need to walk to the last date to find out
        day, remaining = anchor, self.days
        while remaining:
            day += timedelta(days=1)
            if calendar.is_working_day(day):
                remaining -= 1
        return day


@dataclass(frozen=True)
class Computed:
    """What a rule produced: the date the law counts and the date the firm works to."""

    rule_id: str
    rule_version: int
    anchor: date
    nominal: date
    due: date
    presumed: date | None = None
    governing: str = ""


@dataclass(frozen=True)
class Window:
    """A period that opens on a date and closes on an event, or never by itself (§3.4)."""

    rule_id: str
    rule_version: int
    anchor: date
    opens: date
    closing_event: str | None = None
    closes: date | None = None
    presumed: date | None = None
    governing: str = ""


@dataclass(frozen=True)
class Skipped:
    """A rule that does not apply, with the reason the worklist can show (engine spec §3.3)."""

    rule_id: str
    rule_version: int
    reason: str


@dataclass(frozen=True)
class Facts:
    """What is known when a rule is evaluated: attributes, acts done and other dates."""

    attributes: Mapping[str, str] = field(default_factory=dict)
    acts_done: frozenset[str] = frozenset()
    dates: Mapping[str, date] = field(default_factory=dict)

    def to_json(self) -> dict[str, object]:
        """The facts as plain data, for storage with a deadline (engine spec §5.4)."""
        return {
            "attributes": dict(sorted(self.attributes.items())),
            "acts_done": sorted(self.acts_done),
            "dates": {k: v.isoformat() for k, v in sorted(self.dates.items())},
        }

    @classmethod
    def from_json(cls, data: object) -> Facts:
        """Read stored facts back; anything malformed is refused."""
        if (
            not isinstance(data, dict)
            or set(data) != {"attributes", "acts_done", "dates"}
            or not isinstance(data["attributes"], dict)
            or not isinstance(data["acts_done"], list)
            or not isinstance(data["dates"], dict)
        ):
            raise ValueError("facts hold attributes, acts_done and dates")
        texts = [*data["attributes"], *data["attributes"].values(), *data["acts_done"]]
        if not all(isinstance(t, str) for t in [*texts, *data["dates"]]):
            raise ValueError("fact names, attribute values and acts are text")
        try:
            dates = {k: date.fromisoformat(v) for k, v in data["dates"].items()}
        except (TypeError, ValueError):
            raise ValueError("a fact date is an ISO date") from None
        return cls(
            attributes=dict(data["attributes"]),
            acts_done=frozenset(data["acts_done"]),
            dates=dates,
        )


@dataclass(frozen=True)
class Alternative:
    """A further anchor and offset; the latest date of all of them governs."""

    anchor: str
    offset: Offset

    def __post_init__(self) -> None:
        _text("alternative anchor", self.anchor)
        if not isinstance(self.offset, Offset):
            raise RuleError("an alternative requires an offset")


@dataclass(frozen=True)
class WindowSpec:
    """Marks a rule as a window; ``event`` closes it, none leaves it open-ended."""

    event: str | None = None

    def __post_init__(self) -> None:
        if self.event is not None:
            _text("window event", self.event)


def _text(name: str, value: object) -> None:
    if not isinstance(value, str) or not value.strip():
        raise RuleError(f"a rule requires a non-empty {name}")


def _member(name: str, value: object, kind: type[Enum]) -> None:
    if not isinstance(value, kind):
        raise RuleError(f"{name} {value!r} is outside {kind.__name__}")


@dataclass(frozen=True)
class Rule:
    id: str
    profiles: tuple[str, ...]
    version: int
    effective: date
    trigger: str
    anchor: str
    offset: Offset
    rolling: Rolling
    calendar: str
    responsible: Responsible
    criticality: Criticality
    reminder_offsets: tuple[int, ...]
    extendable: bool
    citation: str
    verification_note: str
    presumption: Presumption | None = None
    requires: tuple[tuple[str, str], ...] = ()
    unless_done: str | None = None
    alternatives: tuple[Alternative, ...] = ()
    window: WindowSpec | None = None
    parent: str | None = None
    when: str | None = None

    def __post_init__(self) -> None:
        for name in ("id", "trigger", "anchor", "calendar", "citation", "verification_note"):
            _text(name, getattr(self, name))
        if not self.profiles or any(not isinstance(p, str) or not p.strip() for p in self.profiles):
            raise RuleError("a rule requires at least one non-empty profile")
        if isinstance(self.version, bool) or not isinstance(self.version, int) or self.version < 1:
            raise RuleError(f"version must be a positive whole number, got {self.version!r}")
        if not isinstance(self.effective, date):
            raise RuleError("a rule requires an effective date")
        if not isinstance(self.offset, Offset):
            raise RuleError("a rule requires an offset")
        if self.presumption is not None and not isinstance(self.presumption, Presumption):
            raise RuleError("presumption must be a Presumption or absent")
        if any(
            not isinstance(r, tuple)
            or len(r) != 2
            or not all(isinstance(x, str) and x.strip() for x in r)
            for r in self.requires
        ):
            raise RuleError("a requirement is a non-empty attribute and a non-empty value")
        if len({name for name, _ in self.requires}) != len(self.requires):
            raise RuleError("a rule requires each attribute at most once")
        if self.unless_done is not None:
            _text("unless_done act", self.unless_done)
        if not all(isinstance(a, Alternative) for a in self.alternatives):
            raise RuleError("alternatives must be Alternative values")
        names = [self.anchor, *(a.anchor for a in self.alternatives)]
        if len(set(names)) != len(names):
            raise RuleError("a rule's anchors must be distinct")
        if self.window is not None:
            if not isinstance(self.window, WindowSpec):
                raise RuleError("window must be a WindowSpec or absent")
            if self.window.event in names:
                raise RuleError("a window's closing event must differ from the rule's anchors")
        if self.when is not None:
            try:
                compile_expression(self.when)
            except ExpressionError as error:
                raise RuleError(f"when: {error}") from None
        if self.parent is not None:
            _text("parent rule id", self.parent)
            if self.parent == self.id:
                raise RuleError(f"rule {self.id} cannot be its own parent")
        _member("rolling", self.rolling, Rolling)
        _member("responsible", self.responsible, Responsible)
        _member("criticality", self.criticality, Criticality)
        if not isinstance(self.extendable, bool):
            raise RuleError("extendable is true or false")
        offsets = self.reminder_offsets
        if any(isinstance(o, bool) or not isinstance(o, int) or o < 0 for o in offsets):
            raise RuleError("reminder offsets are whole days, zero or more")
        if len(set(offsets)) != len(offsets):
            raise RuleError("reminder offsets must not repeat")

    def with_amount(self, amount: int) -> Rule:
        """The rule with a local override of its offset's amount (engine spec §5.3, REQ-DE-077).

        Only the amount is replaced: unit and convention stay the rule's. The replacement
        must have the sign of the rule's amount and a greater magnitude, so the period can
        only be lengthened, never shortened.
        """
        own = self.offset.amount
        if isinstance(amount, bool) or not isinstance(amount, int):
            raise RuleError(f"an offset amount is a whole number, got {amount!r}")
        if own == 0 or amount * own <= 0 or abs(amount) <= abs(own):
            raise RuleError(
                f"an override must lengthen the period: {amount} against the rule's {own} "
                f"{self.offset.unit.value}"
            )
        return replace(self, offset=replace(self.offset, amount=amount))

    def _check(self, anchor: date, calendar: OfficeCalendar) -> None:
        if anchor < self.effective:
            raise BeforeEffective(
                f"rule {self.id} v{self.version} is effective from {self.effective}, "
                f"anchor is {anchor}"
            )
        if calendar.name != self.calendar:
            raise CalendarMismatch(f"rule names calendar {self.calendar!r}, got {calendar.name!r}")

    @contextmanager
    def _in_range(self, anchor: date) -> Iterator[None]:
        # ``date`` arithmetic raises OverflowError, which no caller takes for a refusal.
        try:
            yield
        except OverflowError:
            raise DateOutOfRange(
                f"rule {self.id}: from {anchor}, the period leaves the range of dates"
            ) from None

    def _nominal(
        self, anchor: date, calendar: OfficeCalendar, others: Mapping[str, date] | None
    ) -> tuple[date, date | None, str]:
        presumed = self.presumption.apply(anchor, calendar) if self.presumption else None
        nominal = self.offset.apply(presumed if presumed is not None else anchor)
        governing = self.anchor
        for alternative in self.alternatives:
            given = (others or {}).get(alternative.anchor)
            if given is None:
                raise MissingFact(
                    f"rule {self.id} needs the date of {alternative.anchor!r}, which is not given"
                )
            candidate = alternative.offset.apply(given)
            if candidate > nominal:
                nominal, governing = candidate, alternative.anchor
        return nominal, presumed, governing

    def compute(
        self, anchor: date, calendar: OfficeCalendar, others: Mapping[str, date] | None = None
    ) -> Computed:
        """Compute the dates; ``others`` gives the dates of the alternatives' anchors."""
        if self.window is not None:
            raise WindowError(f"rule {self.id} is a window and has no due date to compute")
        self._check(anchor, calendar)
        with self._in_range(anchor):
            nominal, presumed, governing = self._nominal(anchor, calendar, others)
            due = roll(nominal, calendar, self.rolling, named=self.calendar)
        return Computed(self.id, self.version, anchor, nominal, due, presumed, governing)

    def open_window(
        self, anchor: date, calendar: OfficeCalendar, others: Mapping[str, date] | None = None
    ) -> Window:
        """Compute a window's opening date and, if its event is dated in ``others``, its close."""
        if self.window is None:
            raise WindowError(f"rule {self.id} is a point and has no window to open")
        self._check(anchor, calendar)
        with self._in_range(anchor):
            opens, presumed, governing = self._nominal(anchor, calendar, others)
        event = self.window.event
        closes = (others or {}).get(event) if event is not None else None
        if closes is not None and closes < opens:
            raise WindowError(
                f"rule {self.id}: {event!r} on {closes} is before the window opens on {opens}"
            )
        return Window(self.id, self.version, anchor, opens, event, closes, presumed, governing)

    def evaluate(
        self, anchor: date, calendar: OfficeCalendar, facts: Facts
    ) -> Computed | Window | Skipped:
        """Apply the rule's conditions, then compute (engine spec §3.3)."""
        self._check(anchor, calendar)
        # By name, and every one stated before any is compared, so the order the rule writes
        # them in changes nothing (engine spec §3.3).
        required = sorted(self.requires)
        for attribute, _ in required:
            if attribute not in facts.attributes:
                raise MissingFact(f"rule {self.id} needs {attribute!r}, which is not stated")
        for attribute, value in required:
            if facts.attributes[attribute] != value:
                return Skipped(
                    self.id,
                    self.version,
                    f"{attribute} is {facts.attributes[attribute]!r}, rule requires {value!r}",
                )
        if self.unless_done is not None and self.unless_done in facts.acts_done:
            return Skipped(self.id, self.version, f"{self.unless_done!r} is recorded as done")
        if self.when is not None:
            try:
                holds = evaluate_expression(
                    compile_expression(self.when),
                    anchor,
                    facts.attributes,
                    facts.acts_done,
                    facts.dates,
                )
            except Unstated as error:
                raise MissingFact(f"rule {self.id} needs a fact: {error}") from None
            if not holds:
                return Skipped(self.id, self.version, f"when {self.when} is false")
        if self.window is not None:
            return self.open_window(anchor, calendar, facts.dates)
        return self.compute(anchor, calendar, facts.dates)


class MissingParent(ChainError):
    """A rule names a parent that the set does not hold."""


def check_chains(rules: Iterable[Rule]) -> None:
    """Refuse rules whose parents disagree, are missing or lead back to themselves (§3.5)."""
    parents: dict[str, str | None] = {}
    for rule in rules:
        if parents.setdefault(rule.id, rule.parent) != rule.parent:
            raise ChainError(f"rule {rule.id} is given two different parents")
    missing = None
    for rule_id in parents:
        seen, child = {rule_id}, rule_id
        while (parent := parents[child]) is not None:
            if parent not in parents:
                missing = missing or f"rule {child} follows {parent!r}, which is not in the set"
                break
            if parent in seen:
                raise ChainError(f"rule {rule_id} is part of a cycle through {parent!r}")
            seen.add(parent)
            child = parent
    # A cycle is reported first: a parent left to import must not hide one.
    if missing:
        raise MissingParent(missing)


def spawn(
    rules: Iterable[Rule],
    parent_id: str,
    completed: date,
    calendars: Mapping[str, OfficeCalendar],
    facts: Facts,
) -> list[Computed | Window | Skipped]:
    """Evaluate the rules chained to ``parent_id``, anchored at its completion date (one step)."""
    rules = list(rules)
    check_chains(rules)
    results: list[Computed | Window | Skipped] = []
    for rule in rules:
        if rule.parent != parent_id:
            continue
        if rule.calendar not in calendars:
            raise CalendarMismatch(f"rule {rule.id} names calendar {rule.calendar!r}, not given")
        results.append(rule.evaluate(completed, calendars[rule.calendar], facts))
    return results
