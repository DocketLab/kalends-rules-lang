"""Long presumptions, stored facts, chains and coverage. Verifies engine spec §3.2, §3.5,
§4.3, §4.4, §5.4; Kalends REQ-DE-045, 052, 058, 066.

Synthetic throughout: no jurisdiction figure is encoded (AGENTS.md).
"""

from datetime import date

import pytest

from kalends_engine.dates import OfficeCalendar
from kalends_engine.fixtures import LEAP_DAY, MONTH_END, coverage_gaps
from kalends_engine.pack import parse_pack
from kalends_engine.pack_checksum import main
from kalends_engine.rules import (
    ChainError,
    Counting,
    Facts,
    MissingParent,
    Presumption,
    check_chains,
)

from .test_engine_pack import pack
from .test_engine_rules import chained


def test_a_long_count_of_working_days_is_made():
    # 200 weeks of five working days: 1400 calendar days from a Monday.
    presumption = Presumption(1000, Counting.WORKING)
    assert presumption.apply(date(2024, 1, 1), OfficeCalendar("c")) == date(2027, 11, 1)


def test_a_calendar_with_no_working_weekday_is_refused():
    closed = OfficeCalendar("c", weekend=frozenset(range(7)))
    with pytest.raises(ValueError, match="no working day"):
        Presumption(1, Counting.WORKING).apply(date(2024, 1, 1), closed)


@pytest.mark.parametrize(
    "change",
    [
        {"attributes": {"a": None}},
        {"attributes": {1: "a"}},
        {"acts_done": [1]},
        {"dates": {1: "2024-01-01"}},
    ],
)
def test_stored_facts_that_are_not_text_are_refused(change):
    with pytest.raises(ValueError, match="are text"):
        Facts.from_json({"attributes": {}, "acts_done": [], "dates": {}, **change})


def test_one_id_with_two_parents_is_refused():
    rules = [chained("A", "B"), chained("B", "A"), chained("A", None)]
    with pytest.raises(ChainError, match="two different parents"):
        check_chains(rules)


def test_a_cycle_is_reported_before_a_missing_parent():
    rules = [chained("A", "X"), chained("B", "C"), chained("C", "B")]
    with pytest.raises(ChainError, match="cycle") as raised:
        check_chains(rules)
    assert not isinstance(raised.value, MissingParent)


def test_a_skipped_fixture_covers_neither_a_leap_day_nor_a_month_end():
    document = pack()
    document["rules"][0]["unless_done"] = "act"
    document["fixtures"] = [
        {
            "rule": "T-1",
            "version": 1,
            "anchor": "2024-02-29",
            "facts": {"acts_done": ["act"]},
            "expected": {"skipped": True},
        }
    ]
    gaps = {g.case for g in coverage_gaps(parse_pack(document))}
    assert {LEAP_DAY, MONTH_END} <= gaps


def test_the_checksum_command_reports_a_file_it_cannot_read(tmp_path, capsys):
    assert main([str(tmp_path / "absent.yaml")]) == 1
    assert "cannot read the file" in capsys.readouterr().out
