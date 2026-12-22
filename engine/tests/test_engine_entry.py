"""Reading one pasted pack entry. Verifies engine spec §5.1; Kalends REQ-DE-122 (REQ-DE-056).

Synthetic text only: no jurisdiction figure is encoded (AGENTS.md).
"""

import pytest

from kalends_engine.pack import PackError, load_entry, parse_calendar

CALENDAR = """\
name: test-office
weekend: [5, 6]
holidays: [2026-12-25, "2026-01-01"]
closures: []
"""


def test_an_entry_is_a_mapping_with_iso_dates():  # REQ-DE-122
    entry = load_entry(CALENDAR)
    assert entry["holidays"] == ["2026-12-25", "2026-01-01"]
    assert parse_calendar(entry).name == "test-office"


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("name: a\nname: b\n", "appears twice"),
        ("a: &x 1\nb: *x\n", "anchors and aliases"),
        ("a: 1\n---\nb: 2\n", "not valid YAML"),
        ("- name: a\n", "a mapping"),
        ("plain text", "a mapping"),
        ("1: one\n", "field names are text"),
        ("day: 2026-01-01T10:00:00\n", "date and time"),
        ("when: [2026-01-01 10:00:00]\n", "date and time"),
        ("a: [1\n", "not valid YAML"),
    ],
)
def test_text_that_is_not_one_plain_entry_is_refused(text, said):  # REQ-DE-122
    with pytest.raises(PackError, match=said):
        load_entry(text)
