"""Running fixtures and the coverage rule. Verifies engine spec §4.3, §5.2;
Kalends REQ-DE-057, REQ-DE-058.

The pack is synthetic: no jurisdiction figure is encoded (AGENTS.md).
"""

import copy

import pytest

from kalends_engine.dates import OfficeCalendar
from kalends_engine.fixtures import (
    LEAP_DAY,
    MONTH_END,
    PRESUMPTION,
    ROLL,
    NotExportable,
    check_exportable,
    coverage_gaps,
    run_fixtures,
)
from kalends_engine.pack import parse_pack
from tests.test_engine_pack import RULE, pack

LEAP = {
    "rule": "T-1",
    "version": 1,
    "anchor": "2024-01-31",
    "expected": {"nominal": "2024-02-29", "due": "2024-02-29"},
}
ROLLED = {
    "rule": "T-1",
    "version": 1,
    "anchor": "2024-02-03",
    "expected": {"nominal": "2024-03-03", "due": "2024-03-04"},
}


def doc(*fixtures, **rule):
    d = pack()
    d["rules"][0].update(rule)
    d["fixtures"] = [copy.deepcopy(f) for f in fixtures]
    return d


def cases(gaps):
    return {g.case for g in gaps}


def test_req_de_057_passing_fixtures_for_a_point():
    results = run_fixtures(parse_pack(doc(LEAP, ROLLED)))
    assert [(r.index, r.passed, r.detail) for r in results] == [(0, True, ""), (1, True, "")]


def test_req_de_057_a_window_and_a_skipped_result():
    d = doc(
        {
            "rule": "T-1",
            "version": 1,
            "anchor": "2024-01-10",
            "facts": {"attributes": {"size": "small"}, "dates": {"grant": "2025-05-05"}},
            "expected": {"opens": "2024-02-10", "closes": "2025-05-05"},
        },
        {
            "rule": "T-1",
            "version": 1,
            "anchor": "2024-01-10",
            "facts": {"attributes": {"size": "large"}},
            "expected": {"skipped": True},
        },
        window={"event": "grant"},
        requires={"size": "small"},
    )
    assert all(r.passed for r in run_fixtures(parse_pack(d)))


@pytest.mark.parametrize(
    ("expected", "text"),
    [
        ({"nominal": "2024-02-28", "due": "2024-02-29"}, "nominal"),
        ({"nominal": "2024-02-29", "due": "2024-03-01"}, "due"),
        ({"opens": "2024-02-29"}, "window"),
        ({"skipped": True}, "skipped"),
    ],
)
def test_req_de_057_a_mismatch_is_a_failure_saying_what_differed(expected, text):
    d = doc({**LEAP, "expected": expected})
    (result,) = run_fixtures(parse_pack(d))
    assert not result.passed
    assert text in result.detail


def test_req_de_057_a_date_left_out_is_not_compared():
    d = doc(
        {
            "rule": "T-1",
            "version": 1,
            "anchor": "2024-01-10",
            "facts": {"dates": {"grant": "2025-05-05"}},
            "expected": {"opens": "2024-02-10"},
        },
        window={"event": "grant"},
    )
    assert run_fixtures(parse_pack(d))[0].passed
    d["fixtures"][0]["expected"]["closes"] = "2025-05-06"
    assert not run_fixtures(parse_pack(d))[0].passed


def test_req_de_057_errors_are_failures_and_the_others_still_run():
    d = doc(
        {**LEAP, "anchor": "2019-01-31"},  # before the effective date
        {**LEAP, "version": 7},  # no such version (the pack still builds only via set check)
        LEAP,
    )
    d["rules"].append(copy.deepcopy(RULE) | {"version": 7})
    d["rules"][1]["alternatives"] = [{"anchor": "other", "offset": {"amount": 1, "unit": "days"}}]
    results = run_fixtures(parse_pack(d))
    assert [r.passed for r in results] == [False, False, True]
    assert "BeforeEffective" in results[0].detail
    assert "MissingFact" in results[1].detail


def test_req_de_057_a_calendar_supplied_fills_a_gap_but_never_overrides():
    d = doc(LEAP)
    d["rules"][0]["calendar"] = "elsewhere"
    d["manifest"]["dependencies"] = [{"pack": "base", "version": "1"}]
    parsed = parse_pack(d)
    (missing,) = run_fixtures(parsed)
    assert not missing.passed
    assert "elsewhere" in missing.detail
    assert run_fixtures(parsed, {"elsewhere": OfficeCalendar(name="elsewhere")})[0].passed
    # The pack's own calendar is not replaced by a caller's of the same name.
    d = doc(ROLLED)
    parsed = parse_pack(d)
    open_calendar = {"test-office": OfficeCalendar(name="test-office", weekend=frozenset())}
    assert run_fixtures(parsed, open_calendar)[0].passed


def test_req_de_058_no_fixture_means_every_applicable_gap():
    parsed = parse_pack(doc())
    assert cases(coverage_gaps(parsed)) == {LEAP_DAY, MONTH_END, ROLL}
    assert all((g.rule, g.version) == ("T-1", 1) for g in coverage_gaps(parsed))
    with pytest.raises(NotExportable, match=r"T-1 v1 lacks a leap day"):
        check_exportable(parsed)


def test_req_de_058_each_case_is_found_by_a_fixture_that_states_it():
    assert cases(coverage_gaps(parse_pack(doc(LEAP)))) == {ROLL}
    assert cases(coverage_gaps(parse_pack(doc(ROLLED)))) == {LEAP_DAY, MONTH_END}
    check_exportable(parse_pack(doc(LEAP, ROLLED)))


def test_req_de_058_a_leap_day_in_the_due_or_opening_date_counts():
    shifted = {
        **LEAP,
        "anchor": "2024-01-15",
        "expected": {"nominal": "2024-02-15", "due": "2024-02-15"},
    }
    assert LEAP_DAY in cases(coverage_gaps(parse_pack(doc(shifted, ROLLED))))
    fixture = {
        **LEAP,
        "anchor": "2024-01-29",
        "expected": {"nominal": "2024-02-29", "due": "2024-02-29"},
    }
    assert LEAP_DAY not in cases(coverage_gaps(parse_pack(doc(fixture, ROLLED))))


def test_req_de_058_inapplicable_cases_are_not_demanded():
    day_rule = doc(LEAP, offset={"amount": 5, "unit": "days"}, rolling="none")
    day_rule["fixtures"] = [
        {
            "rule": "T-1",
            "version": 1,
            "anchor": "2024-02-24",
            "expected": {"nominal": "2024-02-29", "due": "2024-02-29"},
        }
    ]
    assert coverage_gaps(parse_pack(day_rule)) == []
    window = doc(rolling="forward", window={})
    window["fixtures"] = [
        {
            "rule": "T-1",
            "version": 1,
            "anchor": "2024-01-31",
            "expected": {"opens": "2024-02-29"},
        }
    ]
    assert cases(coverage_gaps(parse_pack(window))) == set()


def test_req_de_058_a_presumption_needs_a_computed_fixture():
    presumed = {"presumption": {"days": 3, "counting": "calendar"}}
    skipped = {
        "rule": "T-1",
        "version": 1,
        "anchor": "2024-01-31",
        "expected": {"skipped": True},
    }
    d = doc(skipped, **presumed)
    d["rules"][0]["unless_done"] = "act"
    d["fixtures"][0]["facts"] = {"acts_done": ["act"]}
    assert PRESUMPTION in cases(coverage_gaps(parse_pack(d)))
    # 2024-01-26 + 3 days = 2024-01-29, + 1 month = 2024-02-29.
    ok = {**LEAP, "anchor": "2024-01-26"}
    d = doc(ok, ROLLED, **presumed)
    d["fixtures"][1]["expected"] = {"nominal": "2024-03-06", "due": "2024-03-06"}
    assert PRESUMPTION not in cases(coverage_gaps(parse_pack(d)))


def test_req_de_058_a_failing_fixture_does_not_count():
    wrong = {**LEAP, "expected": {"nominal": "2024-02-28", "due": "2024-02-29"}}
    assert cases(coverage_gaps(parse_pack(doc(wrong, ROLLED)))) == {LEAP_DAY, MONTH_END}


def test_req_de_058_gaps_name_every_rule_version():
    d = doc(LEAP, ROLLED)
    d["rules"].append(copy.deepcopy(RULE) | {"version": 2})
    gaps = coverage_gaps(parse_pack(d))
    assert {(g.rule, g.version) for g in gaps} == {("T-1", 2)}
    with pytest.raises(NotExportable) as caught:
        check_exportable(parse_pack(d))
    assert caught.value.gaps == gaps
