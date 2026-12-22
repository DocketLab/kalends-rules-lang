"""Bad input is refused, never a crash. Verifies engine spec §4.2, §4.3; Kalends REQ-DE-053..057.

The pack here is synthetic: no jurisdiction figure is encoded (AGENTS.md).
"""

from datetime import date

import pytest

from kalends_engine.dates import OfficeCalendar
from kalends_engine.fixtures import run_fixtures
from kalends_engine.pack import PackError, checksum_of, load_entry, load_pack, parse_pack
from kalends_engine.rules import DateOutOfRange

from .test_engine_pack import pack


@pytest.mark.parametrize(
    "change",
    [
        {"presumption": {"days": 0, "counting": "calendar"}},
        {"alternatives": [{"anchor": "b", "offset": {"amount": 1, "unit": "months"}}]},
        {"alternatives": [{"anchor": "", "offset": {"amount": 1, "unit": "days"}}]},
        {"window": {"event": ""}},
        {"when": ["a"]},
        {"when": {"a": "b"}},
    ],
)
def test_a_bad_rule_field_is_a_pack_error_that_names_the_rule(change):
    document = pack()
    document["rules"][0].update(change)
    with pytest.raises(PackError, match=r"rules\[0\] \(T-1\)"):
        parse_pack(document)


@pytest.mark.parametrize(
    "value",
    ["2026-02-30", "2026-13-01", "!!int x", "!!bool x", "!!timestamp x", "!!float x"],
)
def test_a_value_yaml_cannot_build_is_refused_with_its_line(value):
    for read in (load_pack, load_entry):
        with pytest.raises(PackError, match="line 2: .* is not a valid value"):
            read(f"a: 1\nb: {value}\n")


def test_text_nested_too_deeply_is_refused():
    with pytest.raises(PackError, match="nested too deeply"):
        load_pack("a: " + "[" * 5000 + "]" * 5000)


@pytest.mark.parametrize("value", ["\ud800", 16**5000], ids=["lone-surrogate", "huge-number"])
def test_a_value_that_cannot_be_written_is_refused_by_the_checksum(value):
    with pytest.raises(PackError, match="cannot be checksummed"):
        checksum_of({"a": value})


@pytest.mark.parametrize(
    "change",
    [
        {"offset": {"amount": 10**7, "unit": "days"}},
        {"offset": {"amount": 10**12, "unit": "months", "convention": "clamp"}},
        {"offset": {"amount": 10**5, "unit": "years", "convention": "clamp"}},
        {"presumption": {"days": 10**7, "counting": "calendar"}},
    ],
)
def test_a_period_out_of_range_fails_its_fixture_and_not_the_run(change):
    document = pack()
    document["rules"][0].update(change)
    document["fixtures"] *= 2
    results = run_fixtures(parse_pack(document))
    assert [r.passed for r in results] == [False, False]


def test_rolling_past_the_last_date_is_refused():
    rule = parse_pack(pack()).rules[0]
    closed = OfficeCalendar("test-office", weekend=frozenset(range(7)))
    with pytest.raises(DateOutOfRange):
        rule.compute(date(9999, 11, 30), closed)
