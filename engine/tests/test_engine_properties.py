"""Properties of the engine and the pack format that the register states as wholes.
Verifies engine spec §2, §3, §4;
Kalends REQ-AR-004..009, REQ-DE-001, 002, 005, 006, 008, 025..028, 033.

The rules here are synthetic: no jurisdiction figure is encoded (AGENTS.md).
"""

import ast
import dataclasses
import inspect
from datetime import date
from pathlib import Path

import pytest

from kalends_engine import rules
from kalends_engine.dates import (
    CalendarMismatch,
    Closure,
    EndOfMonth,
    MissingConvention,
    OfficeCalendar,
    add_months,
    roll,
)
from kalends_engine.expressions import ExpressionError, compile_expression
from kalends_engine.fixtures import NotExportable, check_exportable
from kalends_engine.pack import PackError, load_pack, parse_pack
from kalends_engine.rules import (
    Alternative,
    Computed,
    Counting,
    Facts,
    Offset,
    Presumption,
    RuleError,
    Skipped,
    Unit,
    Window,
    WindowSpec,
)
from tests.test_engine_pack import RULE, pack
from tests.test_engine_rules import CAL, make

ENGINE = Path(__file__).resolve().parents[1] / "src" / "kalends_engine"
# The library, without its two commands, which open the files they are given (engine spec §2).
COMMANDS = {"pack_check.py", "pack_checksum.py"}
SOURCES = {
    p.name: ast.parse(p.read_text(encoding="utf-8"))
    for p in sorted(ENGINE.glob("*.py"))
    if p.name not in COMMANDS
}


def calls(tree):
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            f = node.func
            yield f.id if isinstance(f, ast.Name) else getattr(f, "attr", "")


def builtin_calls(tree):
    """Calls of a bare name, so ``re.compile`` is not mistaken for the builtin ``compile``."""
    return {
        n.func.id
        for n in ast.walk(tree)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
    }


# --- REQ-AR-004 pure ---------------------------------------------------------------------


def test_req_ar_004_the_same_inputs_give_the_same_outputs():
    rule = make()
    facts = Facts(attributes={"size": "small"})
    first = rule.evaluate(date(2024, 1, 31), CAL, facts)
    assert all(rule.evaluate(date(2024, 1, 31), CAL, facts) == first for _ in range(5))


def test_req_ar_004_the_engine_does_no_io_and_reads_no_clock():
    forbidden = {"os", "socket", "requests", "urllib", "http", "subprocess", "random", "time"}
    forbidden |= {"sqlite3", "django", "shutil", "pathlib", "logging", "threading"}
    for name, tree in SOURCES.items():
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported |= {a.name.split(".")[0] for a in node.names}
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
        assert not imported & forbidden, (name, imported & forbidden)
        assert not {"open", "today", "now", "utcnow", "input", "print"} & set(calls(tree)), name


# --- REQ-AR-005 no eval ------------------------------------------------------------------


def test_req_ar_005_the_engine_never_runs_text_as_code():
    for name, tree in SOURCES.items():
        assert not {"eval", "exec", "compile", "__import__"} & builtin_calls(tree), name


@pytest.mark.parametrize(
    "text", ["__import__('os')", "eval('1')", "anchor.year == 2024", "len(attributes.x) > 1"]
)
def test_req_ar_005_an_expression_outside_the_language_is_refused(text):
    with pytest.raises(ExpressionError):
        compile_expression(text)


# --- REQ-AR-006 explicit calendar ---------------------------------------------------------


def test_req_ar_006_rolling_takes_its_calendar_as_an_argument_and_has_no_global():
    for fn in (roll, rules.Rule.evaluate):
        param = inspect.signature(fn).parameters["calendar"]
        assert param.default is inspect.Parameter.empty
    for name, tree in SOURCES.items():
        top = [n for n in tree.body if isinstance(n, ast.Assign)]
        assert not [n for n in top if "OfficeCalendar" in ast.dump(n.value)], name
    with pytest.raises(CalendarMismatch):
        make(calendar="other-office").evaluate(date(2024, 1, 31), CAL, Facts())


def test_req_ar_006_the_same_date_rolls_differently_on_another_calendar():
    saturday = date(2024, 3, 2)
    closed = OfficeCalendar(name="x", closures=(Closure(date(2024, 3, 2), date(2024, 3, 5), "t"),))
    assert roll(saturday, OfficeCalendar(name="x"), rules.Rolling.FORWARD) == date(2024, 3, 4)
    assert roll(saturday, closed, rules.Rolling.FORWARD) == date(2024, 3, 6)


# --- REQ-AR-007 explicit end-of-month convention ------------------------------------------


def test_req_ar_007_a_month_or_year_offset_without_a_convention_is_refused():
    with pytest.raises(MissingConvention):
        add_months(date(2024, 1, 31), 1, None)
    for unit in (Unit.MONTHS, Unit.YEARS):
        with pytest.raises(RuleError):
            Offset(1, unit, None)


def test_req_ar_007_the_convention_changes_the_answer():
    clamp = add_months(date(2024, 1, 31), 1, EndOfMonth.CLAMP)
    other = {add_months(date(2024, 1, 31), 1, c) for c in EndOfMonth}
    assert clamp == date(2024, 2, 29) and len(other) > 1


# --- REQ-AR-008 a deadline is a calendar date ---------------------------------------------


def test_req_ar_008_the_engine_computes_calendar_dates_not_instants():
    got = make().evaluate(date(2024, 1, 31), CAL, Facts())
    assert isinstance(got, Computed)
    for value in (got.anchor, got.nominal, got.due):
        assert type(value) is date


# --- REQ-AR-009 replayable ----------------------------------------------------------------


def test_req_ar_009_stored_facts_replay_the_same_computation():
    rule = make(requires=(("size", "small"),), unless_done="filed")
    facts = Facts(attributes={"size": "small"}, dates={"x": date(2024, 5, 1)})
    first = rule.evaluate(date(2024, 1, 31), CAL, facts)
    replay = rule.evaluate(date(2024, 1, 31), CAL, Facts.from_json(facts.to_json()))
    assert replay == first and first.rule_version == rule.version


# --- REQ-DE-001, 002 concepts and the rule's fields ---------------------------------------


def test_req_de_001_the_engine_s_concepts_are_distinct_types():
    # The engine's part of REQ-DE-001: a rule and its results. The deadline, the reminder and
    # the task are the host's records, tested in Kalends.
    kinds = [rules.Rule, Computed, Window, Skipped]
    assert len(set(kinds)) == len(kinds)
    rule = make()
    assert rule.trigger and rule.anchor and rule.offset and rule.reminder_offsets
    got = rule.evaluate(date(2024, 1, 31), CAL, Facts())
    assert got.rule_id == rule.id and got.anchor == date(2024, 1, 31)


def test_req_de_002_a_rule_carries_what_the_register_lists():
    names = {f.name for f in dataclasses.fields(rules.Rule)}
    listed = {
        "id", "profiles", "version", "effective", "trigger", "anchor", "offset", "rolling",
        "calendar", "responsible", "criticality", "reminder_offsets", "extendable", "citation",
        "verification_note",
    }  # fmt: skip
    assert listed <= names
    for field in ("profiles", "citation", "calendar", "effective"):
        with pytest.raises(RuleError):
            make(**{field: ()} if field == "profiles" else {field: ""})


# --- REQ-DE-005 presumptions --------------------------------------------------------------


def test_req_de_005_a_deadline_runs_from_the_presumed_receipt():
    rule = make(
        offset=Offset(10, Unit.DAYS), rolling=rules.Rolling.NONE,
        presumption=Presumption(5, Counting.CALENDAR),
    )  # fmt: skip
    got = rule.evaluate(date(2024, 3, 1), CAL, Facts())
    assert got.presumed == date(2024, 3, 6) and got.nominal == date(2024, 3, 16)


def test_req_de_005_working_day_presumptions_skip_closed_days():
    rule = make(
        offset=Offset(1, Unit.DAYS), rolling=rules.Rolling.NONE,
        presumption=Presumption(2, Counting.WORKING),
    )  # fmt: skip
    friday = date(2024, 3, 1)
    assert rule.evaluate(friday, CAL, Facts()).presumed == date(2024, 3, 5)


# --- REQ-DE-006 conditions ----------------------------------------------------------------


def test_req_de_006_whichever_is_later_governs():
    rule = make(
        offset=Offset(10, Unit.DAYS), rolling=rules.Rolling.NONE,
        alternatives=(Alternative("other anchor", Offset(5, Unit.DAYS)),),
    )  # fmt: skip
    facts = Facts(dates={"other anchor": date(2024, 3, 20)})
    got = rule.evaluate(date(2024, 3, 1), CAL, facts)
    assert got.nominal == date(2024, 3, 25) and got.governing == "other anchor"


def test_req_de_006_only_if_not_done_and_branching_on_an_attribute():
    skip = make(unless_done="filed").evaluate(
        date(2024, 3, 1), CAL, Facts(acts_done=frozenset({"filed"}))
    )
    assert isinstance(skip, Skipped)
    branch = make(requires=(("size", "small"),))
    assert isinstance(
        branch.evaluate(date(2024, 3, 1), CAL, Facts(attributes={"size": "large"})), Skipped
    )
    assert isinstance(
        branch.evaluate(date(2024, 3, 1), CAL, Facts(attributes={"size": "small"})), Computed
    )


# --- REQ-DE-008 windows -------------------------------------------------------------------


def test_req_de_008_open_ended_and_event_terminated_windows():
    open_ended = make(window=WindowSpec()).evaluate(date(2024, 3, 1), CAL, Facts())
    assert isinstance(open_ended, Window) and open_ended.closes is None
    closing = make(window=WindowSpec(event="grant"))
    got = closing.evaluate(date(2024, 3, 1), CAL, Facts(dates={"grant": date(2024, 9, 2)}))
    assert isinstance(got, Window) and got.closes is not None and got.closing_event == "grant"
    pending = closing.evaluate(date(2024, 3, 1), CAL, Facts())
    assert isinstance(pending, Window) and pending.closes is None


# --- REQ-DE-025..028, 033 the pack --------------------------------------------------------


def test_req_de_025_a_pack_is_a_manifest_and_four_directories():
    parsed = parse_pack(pack())
    manifest = parsed.manifest
    for field in ("name", "version", "jurisdictions", "format_version", "author", "licence"):
        assert getattr(manifest, field)
    assert manifest.published and manifest.checksum
    assert parsed.rules and parsed.calendars and parsed.fixtures and parsed.changelog
    for section in ("rules", "calendars", "fixtures", "changelog"):
        broken = pack()
        del broken[section]
        with pytest.raises(PackError):
            parse_pack(broken)


def test_req_de_026_the_text_is_yaml_with_comments_a_reader_can_diff():
    text = (
        "# a practitioner reads this against the statute\n"
        "manifest:\n  name: p\n  version: 1.0.0\n  jurisdictions: [TEST]\n  format_version: 1\n"
        "  author: a\n  licence: l\n  published: 2026-10-17\n  checksum: sha256:0\n"
        "  dependencies: []\n"
        "rules: []\ncalendars: []\nfixtures: []\nchangelog: []\n"
    )
    assert load_pack(text).manifest.name == "p"
    assert RULE["comment"] and parse_pack(pack()).rules[0].id == "T-1"


def test_req_de_027_a_pack_holds_no_executable_code():
    for text in (
        "rules: !!python/object/apply:os.system ['true']\n",
        "x: !!python/name:os.system\n",
    ):
        with pytest.raises(PackError):
            load_pack(text)
    doc = pack()
    doc["rules"][0]["code"] = "print(1)"
    with pytest.raises(PackError):
        parse_pack(doc)
    doc = pack()
    doc["rules"][0]["when"] = "__import__('os')"
    with pytest.raises(PackError):
        parse_pack(doc)


def test_req_de_028_the_format_version_is_separate_and_the_importer_refuses_what_it_cannot_read():
    doc = pack()
    assert parse_pack(doc).manifest.version != str(parse_pack(doc).manifest.format_version)
    doc["manifest"]["format_version"] = 2
    with pytest.raises(PackError):
        parse_pack(doc)


def test_req_de_028_a_pack_may_be_partial_and_name_its_dependencies():
    doc = pack()
    doc["manifest"]["dependencies"] = [{"pack": "base-pack", "version": "1.0.0"}]
    doc["rules"][0]["parent"] = "BASE-1"
    parsed = parse_pack(doc)
    assert parsed.manifest.dependencies[0].pack == "base-pack"
    assert parsed.rules[0].parent == "BASE-1"
    sparse = pack()
    sparse["manifest"]["dependencies"] = [{"pack": "base-pack", "version": "1.0.0"}]
    sparse["calendars"] = []
    assert parse_pack(sparse).calendars == ()


def test_req_de_033_a_rule_without_fixtures_is_not_exportable():
    doc = pack()
    doc["fixtures"] = []
    with pytest.raises(NotExportable):
        check_exportable(parse_pack(doc))
