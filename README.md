# The Kalends rules language

A small language for writing patent deadline rules the way the law states them, `krc`, the compiler that turns them into **rule packs**, and the **rules engine** that computes deadlines from those packs. The engine is the one Kalends, the DocketLab docketing system, computes with.

> **Status: early.** The language is described in [`spec/language.md`](spec/language.md). `krc compile`, `krc fmt` and `krc check` work. The first release is v0.1.0. The engine is described in [`spec/engine.md`](spec/engine.md) and lives in [`engine/`](engine/); it moved here from Kalends at version 0.1.0. The user guide is on the DocketLab website: <https://docketlab.github.io/rules-language/>.

## Why

Kalends reads its deadline rules from rule packs: YAML files in which every rule spells out every field, with no defaults, so that nothing about a fatal deadline is left to a guess. That is the right format for a firm to receive and check, and a laborious one to write by hand.

This language is what a practitioner writes instead:

```
rule xx.oa.response "Response to an office action"
  on office_action_mailed from notification_date
  receipt presumed 15 calendar days later
  due 4 months after, clamp
  criticality fatal
  extendable
  unless done response_filed
  citation "XX Patent Regulations, rule 12(1)"
  verification "Fictional rule. Nothing to verify."

  version 1 effective 2010-01-01
    examples
      2024-01-31 -> nominal 2024-06-15, due 2024-06-17
      2024-03-01 given done response_filed -> skipped
```

*(XX is a fictional office. Every figure in this repository is invented.)*

`krc compile` turns a directory of such files into one pack, with every field written out and the checksum computed. Kalends then reads that pack exactly as it would read one written by hand.

## What it guarantees

- **The pack stays the contract.** The engine reads a compiled pack exactly as it reads one written by hand, and checks it like any other.
- **Legal choices are never defaulted.** The end-of-month convention, presumption counting, criticality, extendability, citation and verification note are written on every rule. A file can share only administrative values: profiles, calendar, rolling, responsibility and reminders.
- **The compiler computes no deadline.** Expected dates in examples are written by the practitioner, and `krc check` hands the pack to the engine to judge them. There is only one date engine, the one Kalends runs, so nothing can disagree with it.
- **Deterministic output.** The same sources give the same pack, byte for byte, so a committed pack can be checked against its sources in CI.

## Using it

```
cargo build --release
target/release/krc compile <pack directory> -o <pack>.yaml          # write the pack
target/release/krc compile --check <pack directory> -o <pack>.yaml  # CI: is the committed pack up to date?
target/release/krc fmt <files or directories>                       # tidy the sources; --check only reports
target/release/krc check <pack directory> --runner "uv run --project engine kalends-pack-check"  # have the engine judge it
```

`krc check` needs the engine, which needs Python and [uv](https://docs.astral.sh/uv/): it compiles the pack and hands it to the engine's pack check, which reads it verified, runs every example and judges coverage. `KRC_RUNNER` can hold the runner instead of `--runner`.

`krc fmt` keeps every comment and never changes what the compiler reads. It re-wraps long citations and notes at 100 characters.

For colours in your editor, see [`editors/`](editors/README.md) (VS Code and Vim).

`--allow-gaps` turns missing example coverage into a warning, for drafts. Every error gives the file, line and column, and says what to write instead.

## Layout

| Path | What it is |
|---|---|
| [`spec/language.md`](spec/language.md) | The language and the compiler's behaviour (normative) |
| [`spec/engine.md`](spec/engine.md) | The engine, pack format 1 and the pack check (normative) |
| [`spec/decisions.md`](spec/decisions.md) | Decisions, append-only |
| [`samples/xx-example/`](samples/xx-example/) | A fictional pack written in the language |
| `src/` | The compiler (Rust) |
| `tests/` | Tests; `tests/golden/` holds packs checked with the engine |
| [`engine/`](engine/) | The engine (Python): `kalends_engine`, its commands and its tests |
| [`editors/`](editors/) | Syntax colouring for VS Code and Vim |
| `tools/` | Commit attribution check |
| [`AGENTS.md`](AGENTS.md) | Rules for contributors, human or agent |

Real rules live in a separate repository, `DocketLab/kalends-rules`.

## Development

```
cargo fmt --check
cargo clippy --all-targets      # CI treats warnings as errors
cargo test
(cd engine && uv sync --locked && uv run pytest -q)
```

## Licence

MIT, see [`LICENSE`](LICENSE), for the compiler and the engine alike. The rule packs the language produces are licensed by their authors. The DocketLab packs are CC-BY-4.0.
