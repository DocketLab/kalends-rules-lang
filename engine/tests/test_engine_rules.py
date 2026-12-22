"""The rule value and its computation. Verifies engine spec §3.1 to §3.5, §5.3, §5.4;
Kalends REQ-DE-044..052.

The rules here are synthetic: no jurisdiction figure is encoded (AGENTS.md).
"""

from dataclasses import replace
from datetime import date

import pytest

from kalends_engine.dates import (
    CalendarMismatch,
    Closure,
    EndOfMonth,
    OfficeCalendar,
    Rolling,
)
from kalends_engine.rules import (
    Alternative,
    BeforeEffective,
    ChainError,
    Computed,
    Counting,
    Criticality,
    Facts,
    MissingFact,
    Offset,
    Presumption,
    Responsible,
    Rule,
    RuleError,
    Skipped,
    Unit,
    Window,
    WindowError,
    WindowSpec,
    check_chains,
    spawn,
)

CAL = OfficeCalendar(name="test-office")


def make(**changes) -> Rule:
    base = Rule(
        id="TEST-001",
        profiles=("TEST",),
        version=1,
        effective=date(2020, 1, 1),
        trigger="test trigger",
        anchor="test anchor",
        offset=Offset(1, Unit.MONTHS, EndOfMonth.CLAMP),
        rolling=Rolling.FORWARD,
        calendar="test-office",
        responsible=Responsible.RESPONSIBLE_ATTORNEY,
        criticality=Criticality.FATAL,
        reminder_offsets=(30, 7),
        extendable=False,
        citation="synthetic, for tests",
        verification_note="not law",
    )
    return replace(base, **changes)


@pytest.mark.parametrize(
    "field", ["id", "trigger", "anchor", "calendar", "citation", "verification_note"]
)
@pytest.mark.parametrize("value", ["", "  ", None])
def test_req_de_044_text_field_required(field, value):
    with pytest.raises(RuleError):
        make(**{field: value})


@pytest.mark.parametrize(
    "changes",
    [
        {"profiles": ()},
        {"profiles": ("",)},
        {"version": 0},
        {"version": True},
        {"effective": None},
        {"offset": None},
        {"rolling": "forward"},
        {"responsible": "attorney"},
        {"criticality": "urgent"},
        {"extendable": None},
        {"reminder_offsets": (-1,)},
        {"reminder_offsets": (7, 7)},
        {"reminder_offsets": (True,)},
    ],
)
def test_req_de_044_refused_at_construction(changes):
    with pytest.raises(RuleError):
        make(**changes)


def test_req_de_044_month_offset_needs_convention():
    with pytest.raises(RuleError):
        Offset(1, Unit.MONTHS)
    with pytest.raises(RuleError):
        Offset(1, Unit.YEARS, "clamp")


def test_req_de_044_day_offset_forbids_convention():
    with pytest.raises(RuleError):
        Offset(10, Unit.DAYS, EndOfMonth.CLAMP)
    assert Offset(10, Unit.DAYS).convention is None


def test_req_de_044_offset_amount_is_whole():
    with pytest.raises(RuleError):
        Offset(1.5, Unit.DAYS)
    with pytest.raises(RuleError):
        Offset(True, Unit.DAYS)


def test_req_de_044_rule_is_immutable():
    with pytest.raises(AttributeError):
        make().version = 2


@pytest.mark.parametrize(
    "offset, anchor, nominal",
    [
        (Offset(1, Unit.MONTHS, EndOfMonth.CLAMP), date(2025, 1, 31), date(2025, 2, 28)),
        (Offset(1, Unit.MONTHS, EndOfMonth.OVERFLOW), date(2025, 1, 31), date(2025, 3, 3)),
        (Offset(12, Unit.MONTHS, EndOfMonth.END_OF_MONTH), date(2025, 1, 15), date(2026, 1, 31)),
        (Offset(1, Unit.YEARS, EndOfMonth.CLAMP), date(2024, 2, 29), date(2025, 2, 28)),
        (Offset(10, Unit.DAYS), date(2025, 2, 25), date(2025, 3, 7)),
        (Offset(-10, Unit.DAYS), date(2025, 3, 7), date(2025, 2, 25)),
        (Offset(-1, Unit.MONTHS, EndOfMonth.CLAMP), date(2025, 3, 31), date(2025, 2, 28)),
    ],
)
def test_req_de_045_nominal_date(offset, anchor, nominal):
    result = make(offset=offset, rolling=Rolling.NONE).compute(anchor, CAL)
    assert result.nominal == result.due == nominal


def test_req_de_045_rolls_and_reports_both_dates():
    # 2025-03-01 is a Saturday.
    result = make(rolling=Rolling.FORWARD, offset=Offset(1, Unit.DAYS)).compute(
        date(2025, 2, 28), CAL
    )
    assert (result.nominal, result.due) == (date(2025, 3, 1), date(2025, 3, 3))
    assert (result.rule_id, result.rule_version, result.anchor) == (
        "TEST-001",
        1,
        date(2025, 2, 28),
    )
    back = make(rolling=Rolling.BACKWARD, offset=Offset(1, Unit.DAYS)).compute(
        date(2025, 2, 28), CAL
    )
    assert back.due == date(2025, 2, 28)


def test_req_de_045_foreign_calendar_refused():
    with pytest.raises(CalendarMismatch):
        make().compute(date(2025, 1, 2), OfficeCalendar(name="elsewhere"))


def test_req_de_045_anchor_before_effective_refused():
    rule = make(effective=date(2025, 1, 1))
    with pytest.raises(BeforeEffective):
        rule.compute(date(2024, 12, 31), CAL)
    assert rule.compute(date(2025, 1, 1), CAL)


# 2025-03-07 is a Friday.
def presumed(days, counting, **changes):
    return make(
        presumption=Presumption(days, counting),
        offset=Offset(10, Unit.DAYS),
        rolling=Rolling.NONE,
        **changes,
    )


def test_req_de_046_calendar_presumption_runs_the_offset_from_the_presumed_date():
    result = presumed(15, Counting.CALENDAR).compute(date(2025, 3, 7), CAL)
    assert result.presumed == date(2025, 3, 22)  # a Saturday: not rolled
    assert result.nominal == result.due == date(2025, 4, 1)
    assert result.anchor == date(2025, 3, 7)


def test_req_de_046_working_presumption_skips_weekends_and_holidays():
    assert presumed(3, Counting.WORKING).compute(date(2025, 3, 7), CAL).presumed == date(
        2025, 3, 12
    )
    holiday = OfficeCalendar(name="test-office", holidays=frozenset({date(2025, 3, 10)}))
    assert presumed(3, Counting.WORKING).compute(date(2025, 3, 7), holiday).presumed == date(
        2025, 3, 13
    )


def test_req_de_046_closure_defers_working_count():
    closed = OfficeCalendar(
        name="test-office", closures=(Closure(date(2025, 3, 10), date(2025, 3, 14)),)
    )
    assert presumed(2, Counting.WORKING).compute(date(2025, 3, 7), closed).presumed == date(
        2025, 3, 18
    )


def test_req_de_046_only_the_final_date_is_rolled():
    rule = make(
        presumption=Presumption(1, Counting.CALENDAR),
        offset=Offset(1, Unit.DAYS),
        rolling=Rolling.FORWARD,
    )
    result = rule.compute(date(2025, 2, 27), CAL)  # presumed Fri 28 Feb, nominal Sat 1 Mar
    assert result.presumed == date(2025, 2, 28)
    assert (result.nominal, result.due) == (date(2025, 3, 1), date(2025, 3, 3))


def test_req_de_046_no_presumption_returns_none():
    assert make().compute(date(2025, 1, 2), CAL).presumed is None


@pytest.mark.parametrize(
    "days, counting",
    [
        (0, Counting.CALENDAR),
        (-1, Counting.WORKING),
        (True, Counting.CALENDAR),
        (1, None),
        (1, "working"),
    ],
)
def test_req_de_046_presumption_refused(days, counting):
    with pytest.raises(RuleError):
        Presumption(days, counting)


def test_req_de_046_rule_refuses_a_non_presumption():
    with pytest.raises(RuleError):
        make(presumption=15)


SMALL = (("entity_size", "small"),)
LARGE = (("entity_size", "large"),)


def test_req_de_047_branches_select_by_attribute():
    small, large = make(id="S", requires=SMALL), make(id="L", requires=LARGE)
    facts = Facts(attributes={"entity_size": "small"})
    assert small.evaluate(date(2025, 1, 2), CAL, facts).rule_id == "S"
    skipped = large.evaluate(date(2025, 1, 2), CAL, facts)
    assert isinstance(skipped, Skipped)
    assert (skipped.rule_id, skipped.rule_version) == ("L", 1)
    assert "entity_size" in skipped.reason


def test_req_de_047_branches_on_language_and_several_attributes():
    rule = make(requires=(("language", "fr"), ("entity_size", "small")))
    both = Facts(attributes={"language": "fr", "entity_size": "small"})
    assert not isinstance(rule.evaluate(date(2025, 1, 2), CAL, both), Skipped)
    other = Facts(attributes={"language": "en", "entity_size": "small"})
    assert isinstance(rule.evaluate(date(2025, 1, 2), CAL, other), Skipped)


def test_req_de_047_missing_attribute_is_an_error_not_a_non_match():
    with pytest.raises(MissingFact):
        make(requires=SMALL).evaluate(date(2025, 1, 2), CAL, Facts())


def test_req_de_047_recorded_act_skips_the_rule():
    rule = make(unless_done="request filed")
    skipped = rule.evaluate(date(2025, 1, 2), CAL, Facts(acts_done=frozenset({"request filed"})))
    assert isinstance(skipped, Skipped) and "request filed" in skipped.reason
    assert not isinstance(rule.evaluate(date(2025, 1, 2), CAL, Facts()), Skipped)


def test_req_de_047_requirement_is_tested_before_the_act():
    rule = make(requires=SMALL, unless_done="x")
    facts = Facts(attributes={"entity_size": "large"}, acts_done=frozenset({"x"}))
    assert "entity_size" in rule.evaluate(date(2025, 1, 2), CAL, facts).reason


def test_req_de_047_calendar_and_effective_date_are_refused_first():
    rule = make(requires=SMALL, effective=date(2025, 1, 1))
    with pytest.raises(BeforeEffective):
        rule.evaluate(date(2024, 12, 1), CAL, Facts())
    with pytest.raises(CalendarMismatch):
        rule.evaluate(date(2025, 2, 1), OfficeCalendar(name="x"), Facts())


@pytest.mark.parametrize(
    "changes",
    [
        {"requires": (("", "x"),)},
        {"requires": (("a", ""),)},
        {"requires": (("a", "1"), ("a", "2"))},
        {"requires": ("a",)},
        {"unless_done": " "},
        {"alternatives": ("b",)},
        {"alternatives": (Alternative("test anchor", Offset(1, Unit.DAYS)),)},
        {"alternatives": (Alternative("b", Offset(1, Unit.DAYS)),) * 2},
    ],
)
def test_req_de_047_conditions_refused_at_construction(changes):
    with pytest.raises(RuleError):
        make(**changes)


def test_req_de_048_the_latest_anchor_governs_and_is_named():
    rule = make(
        offset=Offset(10, Unit.DAYS),
        rolling=Rolling.NONE,
        alternatives=(
            Alternative("b", Offset(5, Unit.DAYS)),
            Alternative("c", Offset(0, Unit.DAYS)),
        ),
    )
    facts = Facts(dates={"b": date(2025, 3, 20), "c": date(2025, 3, 1)})
    result = rule.evaluate(date(2025, 3, 1), CAL, facts)
    assert (result.nominal, result.due, result.governing) == (
        date(2025, 3, 25),
        date(2025, 3, 25),
        "b",
    )
    early = rule.evaluate(
        date(2025, 3, 1), CAL, Facts(dates={"b": date(2025, 2, 1), "c": date(2025, 2, 1)})
    )
    assert (early.nominal, early.governing) == (date(2025, 3, 11), "test anchor")


def test_req_de_048_primary_wins_a_tie():
    rule = make(
        offset=Offset(10, Unit.DAYS),
        rolling=Rolling.NONE,
        alternatives=(Alternative("b", Offset(0, Unit.DAYS)),),
    )
    result = rule.evaluate(date(2025, 3, 1), CAL, Facts(dates={"b": date(2025, 3, 11)}))
    assert result.governing == "test anchor"


def test_req_de_048_missing_alternative_date_is_an_error():
    rule = make(alternatives=(Alternative("b", Offset(1, Unit.DAYS)),))
    with pytest.raises(MissingFact):
        rule.evaluate(date(2025, 3, 1), CAL, Facts())
    with pytest.raises(MissingFact):
        rule.compute(date(2025, 3, 1), CAL)


def test_req_de_048_presumption_touches_the_primary_only_and_rolling_applies_once():
    rule = make(
        presumption=Presumption(2, Counting.CALENDAR),
        offset=Offset(1, Unit.DAYS),
        rolling=Rolling.FORWARD,
        alternatives=(Alternative("b", Offset(0, Unit.DAYS)),),
    )
    # Primary: 24 Feb + 2 = 26 Feb presumed, nominal 27 Feb. Alternative: Saturday 1 March.
    result = rule.evaluate(date(2025, 2, 24), CAL, Facts(dates={"b": date(2025, 3, 1)}))
    assert result.presumed == date(2025, 2, 26)
    assert (result.nominal, result.due, result.governing) == (
        date(2025, 3, 1),
        date(2025, 3, 3),
        "b",
    )


def test_req_de_049_window_rules_are_built():
    assert make(window=WindowSpec()).window.event is None
    assert make(window=WindowSpec("grant")).window.event == "grant"


@pytest.mark.parametrize(
    "changes",
    [
        {"window": WindowSpec("test anchor")},
        {"window": "grant"},
        {
            "window": WindowSpec("other"),
            "alternatives": (Alternative("other", Offset(1, Unit.DAYS)),),
        },
    ],
)
def test_req_de_049_window_refused_at_construction(changes):
    with pytest.raises(RuleError):
        make(**changes)


def test_req_de_049_blank_closing_event_is_refused():
    with pytest.raises(RuleError):
        WindowSpec(" ")


def test_req_de_049_opening_is_not_rolled_and_takes_presumption_and_alternatives():
    # 2024-03-31 is a Sunday: a point would roll to Monday, a window does not.
    rule = make(
        window=WindowSpec(),
        offset=Offset(1, Unit.DAYS),
        calendar="test-office",
    )
    assert CAL.is_working_day(date(2024, 3, 31)) is False
    assert rule.open_window(date(2024, 3, 30), CAL).opens == date(2024, 3, 31)

    later = make(
        window=WindowSpec(),
        presumption=Presumption(10, Counting.CALENDAR),
        alternatives=(Alternative("other", Offset(0, Unit.DAYS)),),
    )
    window = later.open_window(date(2024, 1, 1), CAL, {"other": date(2024, 6, 1)})
    assert window.presumed == date(2024, 1, 11)
    assert window.opens == date(2024, 6, 1)
    assert window.governing == "other"


def test_req_de_050_event_terminated_window_closes_on_the_dated_event():
    rule = make(window=WindowSpec("grant"))
    anchor = date(2024, 1, 10)
    open_ = rule.open_window(anchor, CAL)
    assert (open_.closing_event, open_.closes) == ("grant", None)
    closed = rule.open_window(anchor, CAL, {"grant": date(2025, 5, 5)})
    assert closed.closes == date(2025, 5, 5)
    assert closed.opens == date(2024, 2, 10)


def test_req_de_050_open_ended_window_has_no_closing_event():
    window = make(window=WindowSpec()).open_window(
        date(2024, 1, 10), CAL, {"grant": date(2025, 1, 1)}
    )
    assert (window.closing_event, window.closes) == (None, None)


def test_req_de_050_event_before_opening_is_an_error():
    rule = make(window=WindowSpec("grant"))
    with pytest.raises(WindowError):
        rule.open_window(date(2024, 1, 10), CAL, {"grant": date(2024, 2, 9)})
    assert rule.open_window(date(2024, 1, 10), CAL, {"grant": date(2024, 2, 10)}).closes


def test_req_de_050_point_and_window_are_never_substituted():
    with pytest.raises(WindowError, match="TEST-001"):
        make(window=WindowSpec()).compute(date(2024, 1, 10), CAL)
    with pytest.raises(WindowError, match="TEST-001"):
        make().open_window(date(2024, 1, 10), CAL)


def test_req_de_050_conditions_apply_to_a_window():
    rule = make(window=WindowSpec("grant"), requires=(("size", "small"),), unless_done="file")
    anchor = date(2024, 1, 10)
    assert isinstance(rule.evaluate(anchor, CAL, Facts(attributes={"size": "small"})), Window)
    assert isinstance(rule.evaluate(anchor, CAL, Facts(attributes={"size": "large"})), Skipped)
    done = Facts(attributes={"size": "small"}, acts_done=frozenset({"file"}))
    assert isinstance(rule.evaluate(anchor, CAL, done), Skipped)
    with pytest.raises(BeforeEffective):
        rule.evaluate(date(2019, 1, 1), CAL, Facts(attributes={"size": "small"}))


def chained(rule_id: str, parent: str | None, **changes) -> Rule:
    return make(id=rule_id, parent=parent, **changes)


def test_req_de_051_a_chain_of_three_is_accepted():
    check_chains(
        [chained("A", None), chained("B", "A"), chained("C", "B"), chained("B", "A", version=2)]
    )


@pytest.mark.parametrize("parent", ["", " ", 3])
def test_req_de_051_parent_must_be_a_rule_id(parent):
    with pytest.raises(RuleError):
        chained("B", parent)


def test_req_de_051_a_rule_is_not_its_own_parent():
    with pytest.raises(RuleError, match="A"):
        chained("A", "A")


def test_req_de_051_unknown_parent_is_refused_naming_the_rule():
    with pytest.raises(ChainError, match="B"):
        check_chains([chained("A", None), chained("B", "X")])


def test_req_de_051_a_cycle_is_refused():
    with pytest.raises(ChainError, match="cycle"):
        check_chains([chained("A", "C"), chained("B", "A"), chained("C", "B")])


def test_req_de_052_completion_spawns_chained_rules_in_order_one_step_only():
    rules = [
        chained("A", None),
        chained("B", "A", offset=Offset(10, Unit.DAYS)),
        chained("C", "B"),
        chained("D", "A", window=WindowSpec("end")),
        chained("E", "A", requires=(("size", "small"),)),
        chained("F", None),
    ]
    results = spawn(
        rules, "A", date(2024, 5, 1), {"test-office": CAL}, Facts(attributes={"size": "big"})
    )
    assert [type(r) for r in results] == [Computed, Window, Skipped]
    assert [r.rule_id for r in results] == ["B", "D", "E"]
    assert results[0].anchor == date(2024, 5, 1)
    assert results[0].nominal == date(2024, 5, 11)
    assert results[1].opens == date(2024, 6, 1)


def test_req_de_052_nothing_chained_to_a_parent_spawns_nothing():
    assert spawn([chained("A", None)], "A", date(2024, 5, 1), {}, Facts()) == []


def test_req_de_052_a_broken_set_or_missing_calendar_is_refused():
    with pytest.raises(ChainError):
        spawn([chained("B", "X")], "X", date(2024, 5, 1), {"test-office": CAL}, Facts())
    with pytest.raises(CalendarMismatch):
        spawn([chained("A", None), chained("B", "A")], "A", date(2024, 5, 1), {}, Facts())


def test_req_de_066_facts_round_trip_as_plain_data():
    facts = Facts(
        attributes={"size": "small"},
        acts_done=frozenset({"b", "a"}),
        dates={"grant": date(2024, 2, 29)},
    )
    data = facts.to_json()
    assert data == {
        "attributes": {"size": "small"},
        "acts_done": ["a", "b"],
        "dates": {"grant": "2024-02-29"},
    }
    assert Facts.from_json(data) == facts
    for bad in (None, {}, {"attributes": {}, "acts_done": [], "dates": {"x": "nope"}}):
        with pytest.raises(ValueError):
            Facts.from_json(bad)


def test_req_de_077_an_override_replaces_only_the_amount_and_only_lengthens():
    rule = make(offset=Offset(2, Unit.MONTHS, EndOfMonth.CLAMP))
    longer = rule.with_amount(5)
    assert longer.offset == Offset(5, Unit.MONTHS, EndOfMonth.CLAMP)
    assert replace(longer, offset=rule.offset) == rule  # nothing else changed
    for amount in (2, 1, 0, -5):
        with pytest.raises(RuleError, match="lengthen"):
            rule.with_amount(amount)
    for amount in (True, 2.5):
        with pytest.raises(RuleError, match="whole number"):
            rule.with_amount(amount)
    back = make(offset=Offset(-10, Unit.DAYS))
    assert back.with_amount(-11).offset.amount == -11
    with pytest.raises(RuleError, match="lengthen"):
        back.with_amount(-9)
    with pytest.raises(RuleError, match="lengthen"):
        make(offset=Offset(0, Unit.DAYS)).with_amount(3)


@pytest.mark.parametrize("requires", [(("a", "x"), ("b", "y")), (("b", "y"), ("a", "x"))])
def test_the_order_of_requirements_changes_nothing(requires):
    """Engine spec §3.3; Kalends REQ-DE-048."""
    rule = make(requires=requires)
    with pytest.raises(MissingFact, match="'b'"):
        rule.evaluate(date(2025, 1, 2), CAL, Facts(attributes={"a": "no"}))
    skipped = rule.evaluate(date(2025, 1, 2), CAL, Facts(attributes={"a": "no", "b": "no"}))
    assert skipped.reason == "a is 'no', rule requires 'x'"
