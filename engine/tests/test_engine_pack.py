"""The rule pack document. Verifies engine spec §4.1, §4.2; Kalends REQ-DE-053..056.

The pack here is synthetic: no jurisdiction figure is encoded (AGENTS.md).
"""

import copy
from datetime import date

import pytest

from kalends_engine.dates import EndOfMonth
from kalends_engine.pack import PackError, load_pack, parse_pack
from kalends_engine.rules import Counting, Facts, Unit, WindowSpec

RULE = {
    "id": "T-1",
    "profiles": ["TEST"],
    "version": 1,
    "effective": "2020-01-01",
    "trigger": "a trigger",
    "anchor": "an anchor",
    "offset": {"amount": 1, "unit": "months", "convention": "clamp"},
    "rolling": "forward",
    "calendar": "test-office",
    "responsible": "responsible_attorney",
    "criticality": "fatal",
    "reminder_offsets": [30, 7],
    "extendable": False,
    "citation": "synthetic, for tests",
    "verification_note": "not law",
    "comment": "for the reader",
}


def pack() -> dict:
    return copy.deepcopy(
        {
            "manifest": {
                "name": "test-pack",
                "version": "1.0.0",
                "jurisdictions": ["TEST"],
                "format_version": 1,
                "author": "nobody",
                "licence": "CC-BY-4.0",
                "published": "2026-10-17",
                "checksum": "sha256:0",
                "dependencies": [],
            },
            "rules": [RULE],
            "calendars": [
                {
                    "name": "test-office",
                    "weekend": [5, 6],
                    "holidays": [date(2024, 12, 25)],
                    "closures": [{"first": "2024-08-01", "last": "2024-08-05", "reason": "x"}],
                }
            ],
            "fixtures": [
                {
                    "rule": "T-1",
                    "version": 1,
                    "anchor": "2024-01-31",
                    "expected": {"nominal": "2024-02-29", "due": "2024-02-29"},
                }
            ],
            "changelog": [{"version": "1.0.0", "note": "first"}],
        }
    )


def test_req_de_053_a_minimal_pack_parses():
    parsed = parse_pack(pack())
    assert parsed.manifest.name == "test-pack"
    assert parsed.manifest.published == date(2026, 10, 17)
    assert parsed.rules[0].offset.convention is EndOfMonth.CLAMP
    assert parsed.calendars[0].holidays == {date(2024, 12, 25)}
    assert parsed.fixtures[0].expected.due == date(2024, 2, 29)


@pytest.mark.parametrize("section", ["manifest", "rules", "calendars", "fixtures", "changelog"])
def test_req_de_053_a_missing_section_is_refused(section):
    doc = pack()
    del doc[section]
    with pytest.raises(PackError, match=section):
        parse_pack(doc)


@pytest.mark.parametrize(
    "key",
    [
        "name",
        "version",
        "jurisdictions",
        "author",
        "licence",
        "published",
        "checksum",
        "dependencies",
    ],
)
def test_req_de_053_a_missing_manifest_field_is_refused(key):
    doc = pack()
    del doc["manifest"][key]
    with pytest.raises(PackError, match=key):
        parse_pack(doc)


def test_req_de_053_empty_jurisdictions_are_refused_and_empty_sections_accepted():
    doc = pack()
    doc["manifest"]["jurisdictions"] = []
    with pytest.raises(PackError, match="jurisdictions"):
        parse_pack(doc)
    doc = pack()
    doc.update(rules=[], calendars=[], fixtures=[], changelog=[])
    assert parse_pack(doc).rules == ()


@pytest.mark.parametrize(
    "path",
    [
        ("extra",),
        ("manifest", "extra"),
        ("rules", 0, "extra"),
        ("rules", 0, "offset", "extra"),
        ("calendars", 0, "extra"),
        ("fixtures", 0, "extra"),
        ("fixtures", 0, "expected", "extra"),
        ("changelog", 0, "extra"),
    ],
)
def test_req_de_053_an_undefined_key_is_refused_at_every_level(path):
    doc = pack()
    node = doc
    for step in path[:-1]:
        node = node[step]
    node[path[-1]] = 1
    with pytest.raises(PackError, match="undefined"):
        parse_pack(doc)


@pytest.mark.parametrize("version", [2, 0, -1, True, "1", None])
def test_req_de_054_a_format_other_than_one_is_refused_before_the_rest_is_read(version):
    doc = pack()
    doc["manifest"]["format_version"] = version
    doc["rules"] = ["not even a rule"]
    with pytest.raises(PackError, match=r"format.*\b1\b"):
        parse_pack(doc)


def test_req_de_054_a_newer_format_names_both_versions():
    doc = pack()
    doc["manifest"]["format_version"] = 2
    with pytest.raises(PackError, match=r"2.*1"):
        parse_pack(doc)


def test_req_de_055_a_value_outside_a_closed_set_names_section_position_and_id():
    doc = pack()
    doc["rules"][0]["rolling"] = "sideways"
    with pytest.raises(PackError, match=r"rules\[0\] \(T-1\).*rolling"):
        parse_pack(doc)


def test_req_de_055_engine_refusals_apply_to_entries():
    doc = pack()
    del doc["rules"][0]["offset"]["convention"]
    with pytest.raises(PackError, match=r"T-1.*convention"):
        parse_pack(doc)
    doc = pack()
    doc["rules"][0]["citation"] = " "
    with pytest.raises(PackError, match=r"T-1.*citation"):
        parse_pack(doc)
    doc = pack()
    doc["calendars"][0]["closures"][0]["last"] = "2024-07-01"
    with pytest.raises(PackError, match=r"closures\[0\]"):
        parse_pack(doc)


def test_req_de_055_optional_rule_parts_round_trip():
    doc = pack()
    doc["rules"][0].update(
        presumption={"days": 10, "counting": "working"},
        requires={"size": "small"},
        unless_done="file",
        alternatives=[{"anchor": "other", "offset": {"amount": 3, "unit": "days"}}],
        window={"event": "grant"},
    )
    rule = parse_pack(doc).rules[0]
    assert rule.presumption.counting is Counting.WORKING
    assert rule.requires == (("size", "small"),)
    assert rule.unless_done == "file"
    assert rule.alternatives[0].offset.unit is Unit.DAYS
    assert rule.window == WindowSpec("grant")
    doc["rules"][0]["parent"] = "T-0"
    doc["manifest"]["dependencies"] = [{"pack": "base", "version": "1.0.0"}]
    assert parse_pack(doc).rules[0].parent == "T-0"


def test_req_de_055_fixture_shapes():
    doc = pack()
    doc["fixtures"] = [
        {
            "rule": "T-1",
            "version": 1,
            "anchor": "2024-01-31",
            "facts": {
                "attributes": {"size": "small"},
                "acts_done": ["file"],
                "dates": {"o": "2024-02-01"},
            },
            "expected": {"opens": "2024-02-29", "closes": "2025-01-01"},
        },
        {"rule": "T-1", "version": 1, "anchor": "2024-01-31", "expected": {"skipped": True}},
    ]
    first, second = parse_pack(doc).fixtures
    assert first.facts == Facts({"size": "small"}, frozenset({"file"}), {"o": date(2024, 2, 1)})
    assert first.expected.closes == date(2025, 1, 1)
    assert second.expected.skipped
    for bad in (
        {},
        {"nominal": "2024-01-01"},
        {"opens": "2024-01-01", "due": "2024-01-01"},
        {"skipped": True, "due": "2024-01-01", "nominal": "2024-01-01"},
    ):
        doc["fixtures"][1]["expected"] = bad
        with pytest.raises(PackError, match="expected"):
            parse_pack(doc)


def test_req_de_055_set_checks():
    doc = pack()
    doc["rules"].append(copy.deepcopy(RULE))
    with pytest.raises(PackError, match="twice"):
        parse_pack(doc)
    doc = pack()
    doc["fixtures"][0]["version"] = 2
    with pytest.raises(PackError, match=r"fixtures\[0\]"):
        parse_pack(doc)
    doc = pack()
    doc["rules"].append(copy.deepcopy(RULE) | {"id": "P"})
    doc["rules"].append(copy.deepcopy(RULE) | {"version": 2, "parent": "P"})
    with pytest.raises(PackError, match="different parents"):
        parse_pack(doc)


def test_req_de_055_calendar_and_parent_checks_defer_to_import_with_dependencies():
    for change in ({"calendar": "elsewhere"}, {"parent": "elsewhere"}):
        doc = pack()
        doc["rules"][0].update(change)
        with pytest.raises(PackError, match="elsewhere"):
            parse_pack(doc)
        doc["manifest"]["dependencies"] = [{"pack": "base", "version": "1.0.0"}]
        assert parse_pack(doc).manifest.dependencies[0].pack == "base"


def test_req_de_055_a_cycle_is_deferred_to_import_with_dependencies():
    doc = pack()
    doc["rules"] = [
        copy.deepcopy(RULE) | {"id": "A", "parent": "B"},
        copy.deepcopy(RULE) | {"id": "B", "parent": "A"},
    ]
    doc["fixtures"] = []
    doc["manifest"]["dependencies"] = [{"pack": "base", "version": "1.0.0"}]
    assert len(parse_pack(doc).rules) == 2


def test_req_de_055_a_structure_error_on_a_rule_names_its_id():
    doc = pack()
    doc["rules"][0]["extra"] = 1
    with pytest.raises(PackError, match=r"rules\[0\] \(T-1\).*undefined"):
        parse_pack(doc)


def test_req_de_053_a_missing_manifest_is_a_missing_section():
    doc = pack()
    del doc["manifest"]
    with pytest.raises(PackError, match=r"missing.*manifest"):
        parse_pack(doc)


def test_req_de_055_a_cycle_is_refused():
    doc = pack()
    doc["rules"] = [
        copy.deepcopy(RULE) | {"id": "A", "parent": "B"},
        copy.deepcopy(RULE) | {"id": "B", "parent": "A"},
    ]
    doc["fixtures"] = []
    with pytest.raises(PackError, match="cycle"):
        parse_pack(doc)


YAML_PACK = """\
manifest:
  name: test-pack
  version: "1.0.0"
  jurisdictions: [TEST]
  format_version: 1
  author: nobody
  licence: CC-BY-4.0
  published: 2026-10-17   # a YAML date
  checksum: "sha256:0"
  dependencies: []
rules:
  - id: T-1
    comment: for the reader
    profiles: [TEST]
    version: 1
    effective: 2020-01-01
    trigger: a trigger
    anchor: an anchor
    offset: {amount: 1, unit: months, convention: clamp}
    rolling: forward
    calendar: test-office
    responsible: responsible_attorney
    criticality: fatal
    reminder_offsets: [30, 7]
    extendable: false
    citation: synthetic, for tests
    verification_note: not law
calendars:
  - {name: test-office, weekend: [5, 6], holidays: [2024-12-25], closures: []}
fixtures: []
changelog:
  - {version: "1.0.0", note: first}
"""


def test_req_de_056_a_pack_text_parses_to_the_pack_of_its_document():
    loaded = load_pack(YAML_PACK)
    assert loaded.manifest.published == date(2026, 10, 17)
    assert loaded.rules[0].effective == date(2020, 1, 1)
    assert loaded.calendars[0].holidays == {date(2024, 12, 25)}
    document = pack()
    document["calendars"][0]["closures"] = []
    document["fixtures"] = []
    assert loaded == parse_pack(document)


@pytest.mark.parametrize(
    "text",
    [
        "a: !!python/object/apply:os.system ['true']\n",
        "a: !!python/name:os.system\n",
        "a: 1\na: 2\n",
        "x: &x {a: 1}\ny: *x\n",
        "x: &x {a: 1}\n",
        "? [a, b]\n: x\n",
        "? {a: 1}\n: x\n",
        "base: {a: 1}\nx:\n  <<: {b: 2}\n",
        "a: [1, 2\n",
        "a: 1\n---\nb: 2\n",
        "",
        "- a\n- b\n",
        "just text\n",
    ],
)
def test_req_de_056_unsafe_or_unreadable_text_is_a_pack_error(text):
    with pytest.raises(PackError):
        load_pack(text)


def test_req_de_056_a_repeated_key_deep_in_the_text_names_its_line():
    with pytest.raises(PackError, match=r"line 16.*'version'.*twice"):
        load_pack(
            YAML_PACK.replace(
                "version: 1\n    effective", "version: 1\n    version: 2\n    effective"
            )
        )
    with pytest.raises(PackError, match="twice"):
        load_pack(YAML_PACK + "rules: []\n")


def test_req_de_056_text_is_validated_like_a_document():
    with pytest.raises(PackError, match=r"rules\[0\] \(T-1\).*rolling"):
        load_pack(YAML_PACK.replace("rolling: forward", "rolling: sideways"))
    with pytest.raises(PackError, match="undefined"):
        load_pack(YAML_PACK + "extra: 1\n")
    with pytest.raises(PackError, match="string"):
        load_pack(b"a: 1")  # type: ignore[arg-type]


def test_req_de_055_one_rule_entry_is_built_alone():
    from kalends_engine.pack import parse_rule

    assert parse_rule(copy.deepcopy(RULE)).id == "T-1"
    with pytest.raises(PackError, match=r"rule \(T-1\).*rolling"):
        parse_rule(copy.deepcopy(RULE) | {"rolling": "sideways"})


def test_a_calendar_named_twice_is_refused_with_or_without_dependencies():
    for dependencies in ([], [{"pack": "other", "version": "1"}]):
        document = pack()
        document["manifest"]["dependencies"] = dependencies
        document["calendars"].append({**document["calendars"][0], "holidays": []})
        with pytest.raises(PackError, match="calendar 'test-office' appears twice"):
            parse_pack(document)
