"""The rule pack document, its validation and its checksum (REQ-DE-053..056, 098, 099).

The engine reads no file: it is handed a pack already decoded into mappings, lists,
strings, whole numbers, booleans and dates. Every entry is built into the engine's own
value, so the refusals of ``rules`` apply; any key the format does not define is refused
(engine spec §4.1).
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Hashable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime
from enum import Enum
from typing import Any

import yaml

from kalends_engine.dates import Closure, EndOfMonth, OfficeCalendar, Rolling
from kalends_engine.rules import (
    Alternative,
    ChainError,
    Counting,
    Criticality,
    Facts,
    Offset,
    Presumption,
    Responsible,
    Rule,
    RuleError,
    Unit,
    WindowSpec,
    check_chains,
)

SUPPORTED_FORMAT = 1


class PackError(ValueError):
    """A pack document is malformed, incomplete, or cannot be understood."""


@dataclass(frozen=True)
class Dependency:
    pack: str
    version: str


@dataclass(frozen=True)
class Manifest:
    name: str
    version: str
    jurisdictions: tuple[str, ...]
    format_version: int
    author: str
    licence: str
    published: date
    checksum: str
    dependencies: tuple[Dependency, ...]


@dataclass(frozen=True)
class Expected:
    """What a fixture expects: a point, a window, or a skipped result."""

    nominal: date | None = None
    due: date | None = None
    opens: date | None = None
    closes: date | None = None
    skipped: bool = False


@dataclass(frozen=True)
class Fixture:
    rule: str
    version: int
    anchor: date
    facts: Facts
    expected: Expected
    comment: str = ""


@dataclass(frozen=True)
class Case:
    """A known-good case: a statement about the law on an anchor date for a rule key,
    judged against any version of the rule (engine spec §5.2, REQ-DE-080)."""

    rule: str
    anchor: date
    facts: Facts
    expected: Expected
    comment: str = ""


@dataclass(frozen=True)
class ChangelogEntry:
    version: str
    note: str


@dataclass(frozen=True)
class Pack:
    manifest: Manifest
    rules: tuple[Rule, ...]
    calendars: tuple[OfficeCalendar, ...]
    fixtures: tuple[Fixture, ...]
    changelog: tuple[ChangelogEntry, ...] = field(default=())


class _Where:
    """Reads one mapping strictly, naming where it sits in every error."""

    def __init__(
        self,
        data: object,
        where: str,
        required: set[str],
        optional: frozenset[str] | set[str] = frozenset(),
    ):
        if not isinstance(data, Mapping):
            raise PackError(f"{where}: expected a mapping, got {type(data).__name__}")
        self.data, self.where = data, where
        unknown = set(data) - required - optional
        if unknown:
            raise PackError(f"{where}: undefined key(s) {sorted(map(str, unknown))}")
        missing = required - set(data)
        if missing:
            raise PackError(f"{where}: missing key(s) {sorted(missing)}")

    def has(self, key: str) -> bool:
        return key in self.data

    def raw(self, key: str) -> Any:
        return self.data[key]

    def text(self, key: str) -> str:
        value = self.data[key]
        if not isinstance(value, str) or not value.strip():
            raise PackError(f"{self.where}: {key} must be a non-empty string")
        return value

    def number(self, key: str, minimum: int | None = None) -> int:
        value = self.data[key]
        if isinstance(value, bool) or not isinstance(value, int):
            raise PackError(f"{self.where}: {key} must be a whole number, got {value!r}")
        if minimum is not None and value < minimum:
            raise PackError(f"{self.where}: {key} must be at least {minimum}, got {value}")
        return value

    def boolean(self, key: str) -> bool:
        value = self.data[key]
        if not isinstance(value, bool):
            raise PackError(f"{self.where}: {key} must be true or false, got {value!r}")
        return value

    def day(self, key: str) -> date:
        return _day(self.data[key], f"{self.where}: {key}")

    def member(self, key: str, kind: type[Enum]) -> Any:
        try:
            return kind(self.data[key])
        except ValueError:
            allowed = ", ".join(m.value for m in kind)
            raise PackError(
                f"{self.where}: {key} {self.data[key]!r} is outside the set ({allowed})"
            ) from None

    def items(self, key: str) -> list[Any]:
        value = self.data[key]
        if not isinstance(value, list):
            raise PackError(f"{self.where}: {key} must be a list")
        return value


def _day(value: object, where: str) -> date:
    if isinstance(value, datetime):
        raise PackError(f"{where}: expected a date, got a date and time")
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass
    raise PackError(f"{where}: expected a date (YYYY-MM-DD), got {value!r}")


def _strings(values: object, where: str) -> tuple[str, ...]:
    if not isinstance(values, list) or any(not isinstance(v, str) or not v.strip() for v in values):
        raise PackError(f"{where}: must be a list of non-empty strings")
    return tuple(values)


def _manifest(data: object) -> Manifest:
    keys = {
        "name",
        "version",
        "jurisdictions",
        "format_version",
        "author",
        "licence",
        "published",
        "checksum",
        "dependencies",
    }
    m = _Where(data, "manifest", keys)
    jurisdictions = _strings(m.raw("jurisdictions"), "manifest: jurisdictions")
    if not jurisdictions:
        raise PackError("manifest: jurisdictions must name at least one")
    dependencies = []
    for i, entry in enumerate(m.items("dependencies")):
        d = _Where(entry, f"manifest: dependencies[{i}]", {"pack", "version"})
        dependencies.append(Dependency(d.text("pack"), d.text("version")))
    return Manifest(
        m.text("name"),
        m.text("version"),
        jurisdictions,
        m.number("format_version", 1),
        m.text("author"),
        m.text("licence"),
        m.day("published"),
        m.text("checksum"),
        tuple(dependencies),
    )


def _offset(data: object, where: str) -> Offset:
    o = _Where(data, where, {"amount", "unit"}, {"convention"})
    convention = o.member("convention", EndOfMonth) if o.has("convention") else None
    return Offset(o.number("amount"), o.member("unit", Unit), convention)


_RULE_REQUIRED = {
    "id",
    "profiles",
    "version",
    "effective",
    "trigger",
    "anchor",
    "offset",
    "rolling",
    "calendar",
    "responsible",
    "criticality",
    "reminder_offsets",
    "extendable",
    "citation",
    "verification_note",
}
_RULE_OPTIONAL = {
    "comment",
    "presumption",
    "requires",
    "unless_done",
    "alternatives",
    "window",
    "parent",
    "when",
}


def _rule(data: object, where: str) -> Rule:
    if isinstance(data, Mapping) and isinstance(data.get("id"), str):
        where = f"{where} ({data['id']})"
    r = _Where(data, where, _RULE_REQUIRED, _RULE_OPTIONAL)
    try:
        return _build_rule(r, where)
    except RuleError as error:
        raise PackError(f"{where}: {error}") from None


def _build_rule(r: _Where, where: str) -> Rule:
    extra: dict[str, Any] = {}
    if r.has("presumption"):
        p = _Where(r.raw("presumption"), f"{where}: presumption", {"days", "counting"})
        extra["presumption"] = Presumption(p.number("days"), p.member("counting", Counting))
    if r.has("requires"):
        required = r.raw("requires")
        if not isinstance(required, Mapping):
            raise PackError(f"{where}: requires must be a mapping of attribute to value")
        extra["requires"] = tuple((k, v) for k, v in required.items())
    if r.has("unless_done"):
        extra["unless_done"] = r.raw("unless_done")
    if r.has("parent"):
        extra["parent"] = r.raw("parent")
    if r.has("when"):
        extra["when"] = r.raw("when")
    if r.has("alternatives"):
        alternatives = []
        for i, entry in enumerate(r.items("alternatives")):
            a = _Where(entry, f"{where}: alternatives[{i}]", {"anchor", "offset"})
            alternatives.append(
                Alternative(
                    a.raw("anchor"), _offset(a.raw("offset"), f"{where}: alternatives[{i}]")
                )
            )
        extra["alternatives"] = tuple(alternatives)
    if r.has("window"):
        w = _Where(r.raw("window"), f"{where}: window", set(), {"event"})
        extra["window"] = WindowSpec(w.raw("event") if w.has("event") else None)
    return Rule(
        id=r.raw("id"),
        profiles=tuple(_strings(r.raw("profiles"), f"{where}: profiles")),
        version=r.raw("version"),
        effective=r.day("effective"),
        trigger=r.raw("trigger"),
        anchor=r.raw("anchor"),
        offset=_offset(r.raw("offset"), f"{where}: offset"),
        rolling=r.member("rolling", Rolling),
        calendar=r.raw("calendar"),
        responsible=r.member("responsible", Responsible),
        criticality=r.member("criticality", Criticality),
        reminder_offsets=tuple(r.items("reminder_offsets")),
        extendable=r.raw("extendable"),
        citation=r.raw("citation"),
        verification_note=r.raw("verification_note"),
        **extra,
    )


def parse_rule(entry: object) -> Rule:
    """Build one rule from a pack rule entry, with every refusal of a pack (§5.1)."""
    return _rule(entry, "rule")


def _calendar(data: object, where: str) -> OfficeCalendar:
    c = _Where(data, where, {"name", "weekend", "holidays", "closures"}, {"comment"})
    weekend = c.items("weekend")
    if any(isinstance(d, bool) or not isinstance(d, int) or not 0 <= d <= 6 for d in weekend):
        raise PackError(f"{where}: weekend lists weekdays 0 (Monday) to 6")
    closures = []
    for i, entry in enumerate(c.items("closures")):
        k = _Where(entry, f"{where}: closures[{i}]", {"first", "last"}, {"reason"})
        try:
            closures.append(
                Closure(k.day("first"), k.day("last"), k.text("reason") if k.has("reason") else "")
            )
        except ValueError as error:
            raise PackError(f"{where}: closures[{i}]: {error}") from None
    return OfficeCalendar(
        name=c.text("name"),
        weekend=frozenset(weekend),
        holidays=frozenset(
            _day(h, f"{where}: holidays[{i}]") for i, h in enumerate(c.items("holidays"))
        ),
        closures=tuple(closures),
    )


def parse_calendar(entry: object) -> OfficeCalendar:
    """Build one calendar from a pack calendar entry, with every refusal of a pack (§5.1)."""
    return _calendar(entry, "calendar")


def _facts(data: object, where: str) -> Facts:
    f = _Where(data, where, set(), {"attributes", "acts_done", "dates"})
    attributes = f.raw("attributes") if f.has("attributes") else {}
    if not isinstance(attributes, Mapping) or any(
        not isinstance(k, str) or not isinstance(v, str) for k, v in attributes.items()
    ):
        raise PackError(f"{where}: attributes must map names to strings")
    dates = f.raw("dates") if f.has("dates") else {}
    if not isinstance(dates, Mapping):
        raise PackError(f"{where}: dates must map names to dates")
    return Facts(
        attributes=dict(attributes),
        acts_done=frozenset(_strings(f.raw("acts_done"), f"{where}: acts_done"))
        if f.has("acts_done")
        else frozenset(),
        dates={str(k): _day(v, f"{where}: dates[{k}]") for k, v in dates.items()},
    )


def _expected(data: object, where: str) -> Expected:
    e = _Where(data, where, set(), {"nominal", "due", "opens", "closes", "skipped"})
    days = {k: e.day(k) for k in ("nominal", "due", "opens", "closes") if e.has(k)}
    skipped = e.boolean("skipped") if e.has("skipped") else False
    point = {"nominal", "due"} <= days.keys() and not {"opens", "closes"} & days.keys()
    window = "opens" in days and not {"nominal", "due"} & days.keys()
    if (skipped and days) or sum([point, window, skipped]) != 1:
        raise PackError(
            f"{where}: expected is a nominal and due date, an opening date (and optionally a "
            "closing date), or skipped"
        )
    return Expected(skipped=skipped, **days)


def _fixture(data: object, where: str) -> Fixture:
    f = _Where(data, where, {"rule", "version", "anchor", "expected"}, {"facts", "comment"})
    return Fixture(
        f.text("rule"),
        f.number("version", 1),
        f.day("anchor"),
        _facts(f.raw("facts"), f"{where}: facts") if f.has("facts") else Facts(),
        _expected(f.raw("expected"), f"{where}: expected"),
        f.text("comment") if f.has("comment") else "",
    )


def parse_case(entry: object) -> Case:
    """Build one regression case from an entry shaped like a pack fixture without a version."""
    c = _Where(entry, "case", {"rule", "anchor", "expected"}, {"facts", "comment"})
    return Case(
        c.text("rule"),
        c.day("anchor"),
        _facts(c.raw("facts"), "case: facts") if c.has("facts") else Facts(),
        _expected(c.raw("expected"), "case: expected"),
        c.text("comment") if c.has("comment") else "",
    )


def _changelog(data: object, where: str) -> ChangelogEntry:
    c = _Where(data, where, {"version", "note"})
    return ChangelogEntry(c.text("version"), c.text("note"))


def parse_pack(document: object) -> Pack:
    """Build a pack from a decoded document, refusing anything it cannot understand."""
    if not isinstance(document, Mapping):
        raise PackError("pack: expected a mapping")
    # The format version is read first: a newer pack must not be read as if it were ours.
    if "manifest" not in document:
        raise PackError("pack: missing key(s) ['manifest']")
    manifest_data = document["manifest"]
    version = manifest_data.get("format_version") if isinstance(manifest_data, Mapping) else None
    if isinstance(version, bool) or not isinstance(version, int) or version < 1:
        raise PackError(
            f"manifest: format_version must be a positive whole number, got {version!r} "
            f"(this engine supports format {SUPPORTED_FORMAT})"
        )
    if version > SUPPORTED_FORMAT:
        raise PackError(
            f"pack format {version} is newer than the supported format {SUPPORTED_FORMAT}"
        )
    top = _Where(document, "pack", {"manifest", "rules", "calendars", "fixtures", "changelog"})
    manifest = _manifest(manifest_data)
    rules = tuple(_rule(d, f"rules[{i}]") for i, d in enumerate(top.items("rules")))
    calendars = tuple(_calendar(d, f"calendars[{i}]") for i, d in enumerate(top.items("calendars")))
    fixtures = tuple(_fixture(d, f"fixtures[{i}]") for i, d in enumerate(top.items("fixtures")))
    changelog = tuple(
        _changelog(d, f"changelog[{i}]") for i, d in enumerate(top.items("changelog"))
    )
    pack = Pack(manifest, rules, calendars, fixtures, changelog)
    _check_set(pack)
    return pack


def _check_set(pack: Pack) -> None:
    seen: set[tuple[str, int]] = set()
    parents: dict[str, str | None] = {}
    for rule in pack.rules:
        if (rule.id, rule.version) in seen:
            raise PackError(f"rule {rule.id} version {rule.version} appears twice")
        seen.add((rule.id, rule.version))
        if rule.id in parents and parents[rule.id] != rule.parent:
            raise PackError(f"versions of rule {rule.id} name different parents")
        parents[rule.id] = rule.parent
    for i, fixture in enumerate(pack.fixtures):
        if (fixture.rule, fixture.version) not in seen:
            raise PackError(
                f"fixtures[{i}]: no rule {fixture.rule} version {fixture.version} in the pack"
            )
    names: set[str] = set()
    for calendar in pack.calendars:
        if calendar.name in names:
            raise PackError(f"calendar {calendar.name!r} appears twice")
        names.add(calendar.name)
    if pack.manifest.dependencies:
        return  # calendars and parents may live in a dependency; import checks the whole set
    for rule in pack.rules:
        if rule.calendar not in names:
            raise PackError(f"rule {rule.id} names calendar {rule.calendar!r}, not in the pack")
    try:
        check_chains(pack.rules)
    except ChainError as error:
        raise PackError(str(error)) from None


class _PackLoader(yaml.SafeLoader):
    """The safe decoder, refusing a repeated key (engine spec §4.2)."""

    def construct_object(self, node, deep=False):  # type: ignore[no-untyped-def]
        # PyYAML lets a value it cannot build (30 February, ``!!int x``) out as whatever the
        # conversion raised; a caller handles one kind of failure (engine spec §4.2).
        try:
            return super().construct_object(node, deep)
        except PackError:
            raise
        except (ArithmeticError, AttributeError, LookupError, TypeError, ValueError):
            raise PackError(
                f"line {node.start_mark.line + 1}: {node.value!r} is not a valid value"
            ) from None

    def construct_mapping(self, node, deep=False):  # type: ignore[no-untyped-def]
        seen: set[object] = set()
        for key_node, _ in node.value:
            if key_node.tag == "tag:yaml.org,2002:merge":
                raise PackError(f"line {key_node.start_mark.line + 1}: merge keys are not allowed")
            key = self.construct_object(key_node, deep=True)
            if not isinstance(key, Hashable):
                continue  # the parent refuses an unhashable key, as a YAML error
            if key in seen:
                raise PackError(f"line {key_node.start_mark.line + 1}: key {key!r} appears twice")
            seen.add(key)
        return super().construct_mapping(node, deep)


def _decode(text: str) -> object:
    """The decoded document of a pack text, by the safe decoder (engine spec §4.2)."""
    if not isinstance(text, str):
        raise PackError("pack text must be a string")
    try:
        # Anchors and aliases are refused before any value is built.
        for event in yaml.parse(text, Loader=yaml.SafeLoader):
            if isinstance(event, yaml.AliasEvent) or getattr(event, "anchor", None) is not None:
                raise PackError("anchors and aliases are not allowed in a pack")
        return yaml.load(text, Loader=_PackLoader)
    except yaml.YAMLError as error:
        raise PackError(f"not valid YAML: {error}") from None
    except RecursionError:
        raise PackError("not valid YAML: nested too deeply") from None


def load_pack(text: str) -> Pack:
    """Read a pack from YAML text: safe decoding, then ``parse_pack`` (engine spec §4.2). The
    checksum is not checked; the importer reads with ``load_verified_pack``."""
    return parse_pack(_decode(text))


def _as_json(value: object, where: str) -> object:
    """A decoded value with its dates as ISO text; a date and time is refused."""
    if isinstance(value, datetime):
        raise PackError(f"{where}: expected a date, got a date and time")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Mapping):
        return {k: _as_json(v, f"{where}.{k}") for k, v in value.items()}
    if isinstance(value, list):
        return [_as_json(v, f"{where}[{i}]") for i, v in enumerate(value)]
    return value


def load_entry(text: str) -> dict:
    """One rule, calendar or case entry from YAML text, by the safe decoder of engine spec §4.2,
    as a mapping whose dates are ISO text, ready to store (engine spec §5.1, REQ-DE-122). It is not
    built here: the caller hands it to ``parse_rule``, ``parse_calendar`` or ``parse_case``."""
    entry = _decode(text)
    if not isinstance(entry, Mapping):
        raise PackError("an entry is a mapping of fields")
    if not all(isinstance(k, str) for k in entry):
        raise PackError("an entry's field names are text")
    return _as_json(dict(entry), "entry")  # type: ignore[return-value]


# --- the checksum (engine spec §4.4, REQ-DE-098, 099) ---------------------------------------

_CHECKSUM = re.compile(r"sha256:[0-9a-f]{64}")


def _canonical(value: object, where: str = "pack") -> object:
    """The value as JSON holds it; anything the decoded document never holds is refused."""
    if isinstance(value, date) and not isinstance(value, datetime):
        return value.isoformat()
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, Mapping):
        if not all(isinstance(k, str) for k in value):
            raise PackError(f"{where}: a key that is not text cannot be checksummed")
        return {k: _canonical(v, f"{where}.{k}") for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_canonical(v, f"{where}[{i}]") for i, v in enumerate(value)]
    raise PackError(f"{where}: a {type(value).__name__} cannot be checksummed")


def checksum_of(document: object) -> str:
    """The checksum of a decoded pack document: SHA-256 of its canonical JSON without the
    manifest's ``checksum`` (REQ-DE-098)."""
    if not isinstance(document, Mapping):
        raise PackError("pack: expected a mapping")
    body = dict(document)
    manifest = body.get("manifest")
    if isinstance(manifest, Mapping):
        body["manifest"] = {k: v for k, v in manifest.items() if k != "checksum"}
    canonical = _canonical(body)
    try:
        text = json.dumps(canonical, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        encoded = text.encode("utf-8")
    except ValueError as error:  # a lone surrogate, or a number too long to write
        raise PackError(f"pack: cannot be checksummed: {error}") from None
    return "sha256:" + hashlib.sha256(encoded).hexdigest()


def checksum_of_text(text: str) -> str:
    """The checksum a pack text should carry, for its author (REQ-DE-099)."""
    return checksum_of(_decode(text))


def load_verified_pack(text: str) -> Pack:
    """Read a pack from YAML text and refuse it unless its checksum is well formed and equals
    the computed one; checked before any rule is built (REQ-DE-099)."""
    document = _decode(text)
    if not isinstance(document, Mapping):
        raise PackError("pack: expected a mapping")
    manifest = document.get("manifest")
    stated = manifest.get("checksum") if isinstance(manifest, Mapping) else None
    if not isinstance(stated, str) or not _CHECKSUM.fullmatch(stated):
        raise PackError(
            f"manifest: checksum {stated!r} is not 'sha256:' and 64 lower-case hex digits"
        )
    computed = checksum_of(document)
    if stated != computed:
        raise PackError(f"checksum mismatch: the manifest states {stated}, the pack is {computed}")
    return parse_pack(document)
