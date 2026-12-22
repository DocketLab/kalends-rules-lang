"""The command that checks a pack file with the engine. Verifies engine spec §4.5;
Kalends REQ-DE-131.
"""

import subprocess
import sys
from pathlib import Path

from kalends_engine.pack import checksum_of_text

TOOL = "kalends_engine.pack_check"

# One rule, synthetic and not law, whose fixtures pass and cover every case that applies to it:
# a leap day, a month-end anchor and a roll off the 25 December holiday.
PACK = """\
manifest:
  name: check-pack
  version: "1.0.0"
  jurisdictions: [TEST]
  format_version: 1
  author: nobody
  licence: CC-BY-4.0
  published: 2026-12-19
  checksum: "sha256:0"
  dependencies: []
rules:
  - id: T-1
    profiles: [TEST]
    version: 1
    effective: 2020-01-01
    trigger: a_trigger
    anchor: an_anchor
    offset: {amount: 1, unit: months, convention: clamp}
    rolling: forward
    calendar: test-office
    responsible: responsible_attorney
    criticality: fatal
    reminder_offsets: [7]
    extendable: false
    citation: synthetic, for tests
    verification_note: not law
calendars:
  - {name: test-office, weekend: [5, 6], holidays: [2024-12-25], closures: []}
fixtures:
  - {rule: T-1, version: 1, anchor: 2024-01-29, expected: {nominal: 2024-02-29, due: 2024-02-29}}
  - {rule: T-1, version: 1, anchor: 2024-01-31, expected: {nominal: 2024-02-29, due: 2024-02-29}}
  - {rule: T-1, version: 1, anchor: 2024-11-25, expected: {nominal: 2024-12-25, due: 2024-12-26}}
changelog:
  - {version: "1.0.0", note: first}
"""

# A pack with only a calendar and a rule, for another pack to depend on.
DEPENDENCY = """\
manifest:
  name: dep-pack
  version: "2.0.0"
  jurisdictions: [TEST]
  format_version: 1
  author: nobody
  licence: CC-BY-4.0
  published: 2026-12-19
  checksum: "sha256:0"
  dependencies: []
rules:
  - id: D-1
    profiles: [TEST]
    version: 1
    effective: 2020-01-01
    trigger: a_trigger
    anchor: an_anchor
    offset: {amount: 5, unit: days}
    rolling: none
    calendar: dep-office
    responsible: responsible_attorney
    criticality: routine
    reminder_offsets: []
    extendable: false
    citation: synthetic, for tests
    verification_note: not law
calendars:
  - {name: dep-office, weekend: [5, 6], holidays: [2024-12-25], closures: []}
fixtures:
  - {rule: D-1, version: 1, anchor: 2024-02-24, expected: {nominal: 2024-02-29, due: 2024-02-29}}
changelog:
  - {version: "2.0.0", note: first}
"""


def sealed(text: str) -> str:
    return text.replace('checksum: "sha256:0"', f'checksum: "{checksum_of_text(text)}"')


def write(tmp_path: Path, name: str, text: str) -> str:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return str(path)


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", TOOL, *args], capture_output=True, text=True, check=False
    )


def depending(text: str) -> str:
    """The test pack, made to depend on dep-pack and to use its calendar and follow its rule."""
    return (
        text.replace("dependencies: []", 'dependencies: [{pack: dep-pack, version: "2.0.0"}]')
        .replace("calendar: test-office", "calendar: dep-office\n    parent: D-1")
        .replace(
            "calendars:\n  - {name: test-office, weekend: [5, 6], holidays: [2024-12-25], "
            "closures: []}\n",
            "calendars: []\n",
        )
    )


def test_req_de_131_a_sound_pack_exits_0_with_the_count(tmp_path):
    result = run(write(tmp_path, "p.yaml", sealed(PACK)))
    assert result.returncode == 0, result.stdout
    assert "OK: 1 rule version(s), 3 fixture(s), 0 failing, 0 gap(s)" in result.stdout


def test_req_de_131_every_failing_fixture_and_every_gap_is_reported(tmp_path):
    broken = PACK.replace("due: 2024-12-26", "due: 2024-12-27").replace(
        "anchor: 2024-01-29, expected: {nominal: 2024-02-29, due: 2024-02-29}",
        "anchor: 2024-01-30, expected: {nominal: 2024-02-28, due: 2024-02-28}",
    )
    result = run(write(tmp_path, "p.yaml", sealed(broken)))
    assert result.returncode == 1
    out = result.stdout
    assert out.count("fixture failed: T-1 version 1") == 2, out
    assert "anchor 2024-11-25" in out and "anchor 2024-01-30" in out
    # The roll fixture fails, so it no longer counts towards coverage: the roll is a gap too.
    assert "coverage gap: T-1 version 1 lacks a non-working-day roll" in out
    assert "FAILED: 1 rule version(s), 3 fixture(s), 2 failing, 1 gap(s)" in out


def test_req_de_131_a_gap_alone_fails_the_check(tmp_path):
    no_roll = PACK.replace(
        "  - {rule: T-1, version: 1, anchor: 2024-11-25, expected: {nominal: 2024-12-25, "
        "due: 2024-12-26}}\n",
        "",
    )
    result = run(write(tmp_path, "p.yaml", sealed(no_roll)))
    assert result.returncode == 1
    assert "lacks a non-working-day roll" in result.stdout
    assert "0 failing, 1 gap(s)" in result.stdout


def test_req_de_131_an_altered_or_invalid_pack_is_refused(tmp_path):
    altered = sealed(PACK).replace("not law", "still not law")
    result = run(write(tmp_path, "p.yaml", altered))
    assert result.returncode == 1
    assert "refused: checksum mismatch" in result.stdout
    invalid = sealed(PACK.replace("rolling: forward", "rolling: sideways"))
    result = run(write(tmp_path, "q.yaml", invalid))
    assert result.returncode == 1
    assert "refused:" in result.stdout and "T-1" in result.stdout
    result = run(str(tmp_path / "absent.yaml"))
    assert result.returncode == 1 and "cannot read the file" in result.stdout


def test_req_de_131_misuse_exits_2(tmp_path):
    path = write(tmp_path, "p.yaml", sealed(PACK))
    for args in ([], ["--verbose", path], [path, path], ["--with"]):
        result = run(*args)
        assert result.returncode == 2, args
        assert "Usage:" in result.stdout


def test_req_de_131_a_dependency_supplies_its_calendar_and_completes_the_chain(tmp_path):
    dependent = write(tmp_path, "p.yaml", sealed(depending(PACK)))
    dependency = write(tmp_path, "dep.yaml", sealed(DEPENDENCY))
    result = run("--with", dependency, dependent)
    assert result.returncode == 0, result.stdout
    assert "chain check not run" not in result.stdout
    # Without it, the calendar is not supplied and the chain check is said not to have run.
    alone = run(dependent)
    assert alone.returncode == 1
    assert "chain check not run: the pack depends on dep-pack 2.0.0" in alone.stdout
    assert "calendar 'dep-office' is not supplied" in alone.stdout


def test_req_de_131_an_undeclared_dependency_is_refused(tmp_path):
    other = write(tmp_path, "dep.yaml", sealed(DEPENDENCY))
    result = run("--with", other, write(tmp_path, "p.yaml", sealed(PACK)))
    assert result.returncode == 1
    assert "dep-pack 2.0.0 is not a dependency" in result.stdout


def test_req_de_131_a_cycle_through_a_dependency_is_refused(tmp_path):
    looping = DEPENDENCY.replace("calendar: dep-office", "calendar: dep-office\n    parent: T-1")
    result = run(
        "--with",
        write(tmp_path, "dep.yaml", sealed(looping)),
        write(tmp_path, "p.yaml", sealed(depending(PACK))),
    )
    assert result.returncode == 1
    assert "refused:" in result.stdout and "cycle" in result.stdout


def test_req_de_131_the_command_imports_nothing_of_the_application():
    probe = (
        "import runpy, sys; runpy.run_module(sys.argv[1], run_name='probe'); "
        "print(sorted(m for m in sys.modules if m == 'django' or m.startswith('django.') "
        "or m == 'kalends' or m.startswith('kalends.')))"
    )
    result = subprocess.run(
        [sys.executable, "-c", probe, TOOL], capture_output=True, text=True, check=True
    )
    assert result.stdout.strip() == "[]"


def edited(text: str, name: str, depends: tuple[str, ...] = (), **replace: str) -> str:
    """A sealed copy of a test pack under another name, depending on the named packs."""
    listed = ", ".join(f'{{pack: {d}, version: "2.0.0"}}' for d in depends)
    text = text.replace("name: dep-pack", f"name: {name}")
    text = text.replace("dependencies: []", f"dependencies: [{listed}]")
    for old, new in replace.values():
        assert old in text
        text = text.replace(old, new)
    return sealed(text)


def chain(tmp_path: Path, parent_of_c: str | None = None) -> tuple[str, str, str]:
    """The pack follows a rule of dep-pack, which follows a rule of far-pack."""
    main = write(tmp_path, "a.yaml", sealed(depending(PACK)))
    middle = edited(
        DEPENDENCY, "dep-pack", ("far-pack",), p=("    offset:", "    parent: F-1\n    offset:")
    )
    changes = {"i": ("id: D-1", "id: F-1"), "f": ("rule: D-1", "rule: F-1")}
    if parent_of_c:
        changes["p"] = ("    offset:", f"    parent: {parent_of_c}\n    offset:")
    depends = ("dep-pack",) if parent_of_c else ()
    far = edited(DEPENDENCY, "far-pack", depends, **changes)
    return main, write(tmp_path, "b.yaml", middle), write(tmp_path, "c.yaml", far)


def test_a_dependency_of_a_dependency_is_accepted_in_any_order(tmp_path):
    main, middle, far = chain(tmp_path)
    for files in ((middle, far), (far, middle)):
        result = run("--with", files[0], "--with", files[1], main)
        assert result.returncode == 0, result.stdout
        assert "chain check not run" not in result.stdout


def test_a_parent_that_may_live_further_down_is_left_to_import(tmp_path):
    main, middle, _ = chain(tmp_path)
    result = run("--with", middle, main)
    assert result.returncode == 0, result.stdout
    assert "chain check not run: rule D-1 follows 'F-1'" in result.stdout
    assert "not given with --with: far-pack 2.0.0" in result.stdout


def test_a_cycle_two_dependencies_away_is_refused(tmp_path):
    main, middle, far = chain(tmp_path, parent_of_c="D-1")
    result = run("--with", middle, "--with", far, main)
    assert result.returncode == 1
    assert "cycle" in result.stdout


def calendars_of_two_dependencies(tmp_path: Path, second_holidays: str) -> tuple[str, ...]:
    text = depending(PACK).replace("\n    parent: D-1", "")
    text = text.replace(
        'version: "2.0.0"}]', 'version: "2.0.0"}, {pack: other-pack, version: "2.0.0"}]'
    )
    other = edited(
        DEPENDENCY, "other-pack", h=("holidays: [2024-12-25]", f"holidays: {second_holidays}")
    )
    return (
        write(tmp_path, "a.yaml", sealed(text)),
        write(tmp_path, "b.yaml", sealed(DEPENDENCY)),
        write(tmp_path, "c.yaml", other),
    )


def test_two_dependencies_giving_a_calendar_differently_are_refused(tmp_path):
    main, first, second = calendars_of_two_dependencies(tmp_path, "[]")
    for files in ((first, second), (second, first)):
        result = run("--with", files[0], "--with", files[1], main)
        assert result.returncode == 1
        assert "give calendar 'dep-office' differently" in result.stdout


def test_two_dependencies_giving_the_same_calendar_are_accepted(tmp_path):
    main, first, second = calendars_of_two_dependencies(tmp_path, "[2024-12-25]")
    result = run("--with", first, "--with", second, main)
    assert result.returncode == 0, result.stdout
