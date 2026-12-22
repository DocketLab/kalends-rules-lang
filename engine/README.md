# The Kalends rules engine

`kalends_engine` computes patent deadlines from rules and reads rule packs. It is the engine Kalends computes with and the judge of `krc check`. Its specification is [`../spec/engine.md`](../spec/engine.md).

It is a pure Python library: no I/O, no global state, no framework. It needs only PyYAML, for the safe YAML decoder.

## Commands

```
uv run kalends-pack-check [--with <dependency.yaml>]... <pack.yaml>   # does the pack hold? (engine spec §4.5)
uv run kalends-pack-checksum <pack.yaml> [--check]                   # the checksum it should carry (§4.4)
```

From the repository root, `krc check` uses the first one as its runner:

```
krc check samples/xx-example --runner "uv run --project engine kalends-pack-check"
```

## Using it from another project

Pin an exact commit, never a branch:

```
uv add "kalends-engine @ git+https://github.com/DocketLab/kalends-rules-lang@<commit>#subdirectory=engine"
```

A change that can change a result is a recorded decision and a new minor version (engine spec §6).

## Development

```
uv sync --locked
uv run ruff check . && uv run ruff format --check .
uv run pytest -q
```

## Licence

MIT, see [`LICENSE`](LICENSE).
