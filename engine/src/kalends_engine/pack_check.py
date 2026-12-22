"""Check a rule pack file with the engine: verified reading, chains, fixtures and coverage.

Usage: kalends-pack-check [--with <dependency pack.yaml>]... <pack.yaml>
   or: python3 -m kalends_engine.pack_check [--with <dependency pack.yaml>]... <pack.yaml>

Reads the pack verified, which builds every entry, checks its chains, runs every fixture and
judges coverage, and reports every failing fixture and every gap (engine spec §4.5).
The packs it depends on, directly or through another, are given with --with. It needs the engine
and nothing of an application: no database, no settings, no network.

Exit status: 0 when the pack reads verified, every fixture passes and no gap remains; 1 when it
is refused, a fixture fails or a gap remains; 2 when the command is misused.
"""

import sys
from pathlib import Path

from . import fixtures, pack, rules
from .dates import OfficeCalendar

REFUSED = 1
MISUSED = 2


def _arguments(argv: list[str]) -> tuple[list[str], str] | None:
    """The --with files and the one pack file, or None when the command is misused."""
    dependencies: list[str] = []
    target = None
    i = 0
    while i < len(argv):
        if argv[i] == "--with" and i + 1 < len(argv):
            dependencies.append(argv[i + 1])
            i += 2
            continue
        if argv[i].startswith("-") or target is not None:
            return None
        target = argv[i]
        i += 1
    return (dependencies, target) if target is not None else None


def _read(name: str) -> pack.Pack:
    """A pack file read verified; an unreadable file is a pack error like any other."""
    try:
        text = Path(name).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise pack.PackError(f"cannot read the file: {error}") from None
    return pack.load_verified_pack(text)


def _declared(checked: pack.Pack) -> set[tuple[str, str]]:
    return {(d.pack, d.version) for d in checked.manifest.dependencies}


def _key(checked: pack.Pack) -> tuple[str, str]:
    return checked.manifest.name, checked.manifest.version


def _reached(
    checked: pack.Pack, read: list[tuple[str, pack.Pack]]
) -> tuple[set[tuple[str, str]], list[tuple[str, pack.Pack]]]:
    """Every dependency declared, directly or further down, and the files that none declares."""
    wanted = _declared(checked)
    left = list(read)
    while found := [item for item in left if _key(item[1]) in wanted]:
        for item in found:
            wanted |= _declared(item[1])
            left.remove(item)
    wanted.discard(_key(checked))
    return wanted, left


def _working_days(calendar: OfficeCalendar) -> tuple[object, ...]:
    closures = sorted((c.first, c.last) for c in calendar.closures)
    return calendar.weekend, calendar.holidays, closures


def main(argv: list[str] | None = None) -> int:
    if argv is None:
        argv = sys.argv[1:]
    parsed = _arguments(argv)
    if parsed is None:
        print(__doc__)
        return MISUSED
    dependency_files, name = parsed

    try:
        checked = _read(name)
    except pack.PackError as error:
        print(f"{name}: refused: {error}")
        return REFUSED

    read: list[tuple[str, pack.Pack]] = []
    for file in dependency_files:
        try:
            read.append((file, _read(file)))
        except pack.PackError as error:
            print(f"{file}: refused: {error}")
            return REFUSED
    wanted, undeclared = _reached(checked, read)
    if undeclared:
        file, dependency = undeclared[0]
        label = " ".join(_key(dependency))
        print(f"{file}: refused: {label} is not a dependency of {name}, direct or indirect")
        return REFUSED
    given = [dependency for _, dependency in read]

    # The pack's own calendars take precedence; run_fixtures keeps them (engine spec §4.3).
    own = {c.name for c in checked.calendars}
    named = {r.calendar for r in checked.rules} - own
    calendars: dict[str, OfficeCalendar] = {}
    for dependency in given:
        for calendar in dependency.calendars:
            first = calendars.setdefault(calendar.name, calendar)
            if calendar.name in named and _working_days(first) != _working_days(calendar):
                print(
                    f"{name}: refused: the --with files give calendar {calendar.name!r} differently"
                )
                return REFUSED

    absent = wanted - {_key(d) for d in given}
    listed = ", ".join(f"{p} {v}" for p, v in sorted(absent))
    note = None
    if _declared(checked) & absent:
        note = f"chain check not run: the pack depends on {listed}, not given with --with"
    else:
        try:
            rules.check_chains([*checked.rules, *(r for d in given for r in d.rules)])
        except rules.ChainError as error:
            if not (absent and isinstance(error, rules.MissingParent)):
                print(f"{name}: refused: {error}")
                return REFUSED
            note = f"chain check not run: {error}; not given with --with: {listed}"

    results = fixtures.run_fixtures(checked, calendars)
    failures = [r for r in results if not r.passed]
    gaps = fixtures.coverage_gaps(checked, calendars)
    for result in failures:
        anchor = checked.fixtures[result.index].anchor
        print(
            f"{name}: fixture failed: {result.rule} version {result.version}, "
            f"anchor {anchor}: {result.detail}"
        )
    for gap in gaps:
        print(f"{name}: coverage gap: {gap.rule} version {gap.version} lacks {gap.case}")
    if note:
        print(f"{name}: {note}")
    passed = not failures and not gaps
    print(
        f"{name}: {'OK' if passed else 'FAILED'}: {len(checked.rules)} rule version(s), "
        f"{len(results)} fixture(s), {len(failures)} failing, {len(gaps)} gap(s)"
    )
    return 0 if passed else REFUSED


if __name__ == "__main__":
    sys.exit(main())
