# AGENTS.md

Guidance for any AI agent or human contributor working in this repository. Read it before making any change.

## What this project is

Two things that give deadline rules their meaning, kept together:

- the **Kalends rules language** and its compiler, `krc` (Rust, MIT). Practitioners write patent deadline rules in `.krl` files, and `krc` compiles a directory of them into one **rule pack**, YAML format 1;
- the **Kalends rules engine**, `kalends_engine` in [`engine/`](engine/) (Python, MIT), which computes deadlines from rules, reads packs and judges them (`kalends-pack-check`). It moved here from Kalends ([D-9](spec/decisions.md)).

Kalends, the docketing system, is a separate project and is not open source. It computes every deadline with this engine, pinned to an exact commit. Nothing in this repository depends on Kalends.

## The spec is ground truth

[`spec/language.md`](spec/language.md) says what the language accepts and what the compiler produces. [`spec/engine.md`](spec/engine.md) says what the engine computes, what pack format 1 is and what the engine's commands do.

1. **The spec wins every disagreement.** Code that contradicts it is wrong until the spec is deliberately changed.
2. **A feature does not exist until the spec says it does.** Change the spec first, in the same branch, then the code.
3. **A decision is recorded.** A change that reverses or refines a decision strikes the old row in [`spec/decisions.md`](spec/decisions.md) and adds the next number. Rows are never deleted.
4. **Tests cite the section they verify** (for example `// spec §8.3`, or `engine spec §3.2` in a Python docstring). An engine test also names the Kalends requirement it verifies, where there is one, since Kalends keeps those requirements.

## Design rules

These follow from the spec's principles (§2) and outrank convenience:

- **The pack format is the contract.** Never add a feature the pack cannot express. The format is defined in `spec/engine.md`; format 1 never changes, and a new format is a new number, specified there first, then in `spec/language.md` (§10.1).
- **The engine is a host's dependency.** Kalends pins it and computes fatal deadlines with it. A change after which a pack accepted before gives another result (a date, a kind of result, a skip, a refusal) is a decision, written into `spec/engine.md` first and released as a new minor version (engine spec §6, D-12). Say so in the PR, so that Kalends can review the change before moving its pin.
- **The engine stays pure.** No I/O, no clock, no global state, no framework, only PyYAML beyond the standard library. Only the two commands open the files they are given. Conditions use the restricted expression language: never `eval`, never Python execution (engine spec §2).
- **Never default a legal choice.** The end-of-month convention, presumption counting, criticality, extendability, conditions, citation and verification note are written on every rule. Only `profiles`, `calendar`, `roll`, `responsible` and `remind` may come from `defaults`, and only within one file (D-4).
- **No deadline arithmetic in the compiler.** Its only date operations are checking that a date exists and listing the days of a holiday range. Never generate an expected date, from the engine or otherwise. Example dates are written by people, and the engine judges them (D-5). The engine is the only implementation of the date arithmetic: never write a second one, in Rust or elsewhere.
- **Deterministic output.** Sort by id or name, never by source position or by hash-map order. Same sources, same bytes. The checksum is computed exactly as the engine computes it, and tests hold packs checksummed by the engine itself.
- **No code in the language.** No loops, functions, macros or includes of anything but `.krl` files.
- **Errors are for practitioners.** Every error gives file, line and column, explains in plain words, and says what to write instead. Report every error, not only the first.
- **Fictional examples only.** Samples, tests and documentation use the fictional office *XX* and made-up figures. Real rules, even indicative ones, belong in `DocketLab/kalends-rules`, never here.
- **Editors follow the parser.** A new keyword is added to the grammars in [`editors/`](editors/) and to the website's copy (`layouts/_markup/render-codeblock-krl.html` in `DocketLab.github.io`) in the same change; `cargo test` fails until the grammars have it (`tests/editors.rs`).
- **Few, pinned dependencies.** Prefer the standard library and a hand-written parser. Every dependency is justified in the PR, `Cargo.lock` and `engine/uv.lock` are committed, and CI builds with `--locked`.

## Commands

```
cargo fmt --check                        # rustfmt, 120 columns (rustfmt.toml)
cargo clippy --locked --all-targets      # warnings are errors in CI
cargo test --locked
python3 tools/verify_commits.py          # commit attribution, before pushing a branch

cd engine                                # the engine (Python, uv)
uv sync --locked
uv run ruff check . && uv run ruff format --check .   # 100 columns
uv run pytest -q
```

**Checking with the engine.** A change that can alter a compiled pack (the output, the checksum, a resolved field), or a change of the engine, is checked by having the engine judge the packs:

```
export KRC_RUNNER="uv run --project engine kalends-pack-check"
cargo run -- check samples/xx-example
cargo run -- check tests/packs/features
```

Both must print `OK`; CI runs the same check. Only then update `tests/golden/` (compile each pack and replace the version in the header line with `VERSION`). Never change an expected date in an example to make a test pass: either the example or the compiler is wrong, and a person decides which.

## Review before merge

Nothing is ever committed on `main`. Every change goes on a dedicated branch, is pushed, and is opened as a pull request. The repository owner reviews and merges it. An agent never pushes `main` and never merges its own work.

## Commit attribution

1. **Author and committer are the human owner**, `Romain V. <53906812+rv1nc3nt@users.noreply.github.com>`, set in the repository's local git configuration (`git config --local user.name …`, `user.email …`). An agent never invents an identity.
2. **Every contributing agent is a `Co-Authored-By` trailer**, one per agent, naming itself only, for example `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. The trailers are the last paragraph of the message, after a blank line.
3. Run `python3 tools/verify_commits.py` before pushing. It must exit 0. CI runs it on every pull request.

Anything an agent posts on GitHub under the owner's token (PR descriptions, reviews, replies) ends with a visible signature naming the agent and model. Before posting on a PR, check `gh pr view <n> --json reviews,comments`, post from a file with `--body-file`, and check again afterwards: a submitted review cannot be deleted.
