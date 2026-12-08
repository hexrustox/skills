# description-trigger

Standard-library Python CLI for testing whether a skill's description triggers at the right moments. This directory is one member of the `tools/` uv workspace; `../uv.lock` is the only lock file.

The package has no runtime dependencies. `uv_build` is a build-time backend only.

## Install

```sh
uv tool install --editable .
```

Rerun the install after changing the console entry point or package metadata. Source edits are reflected without reinstalling because the install is editable.

## Run

```sh
description-trigger --help
```

The installed entry point works from any directory. Both `validate` and `evaluate` read `<skill-dir>/tests/description-trigger.json` by default; pass `--cases` to use another file. The smoke test passes `--cases` because its fixture lives at `smoke/description-trigger.json`.

Development fallback:

```sh
uv run description-trigger --help
```

## Test

```sh
uv run python -m unittest discover -s tests -v
```

## Real smoke test

Run after changing probe setup, transcript parsing, or report logic. This test launches real OpenCode, needs network access and a configured provider, and is not part of the unit suite.

Run the smoke test with this session's model, unless the user specifies one: pass `provider/model[#variant]`.

```sh
description-trigger validate smoke/demo-text-audit --cases smoke/description-trigger.json

description-trigger evaluate smoke/demo-text-audit \
  --cases smoke/description-trigger.json \
  --model <provider/model[#variant]> \
  --keep
```

Accept exit 0 (every case matched) or exit 1 (at least one decisive mismatch). Both mean the probes ran and the report is usable. Exit 2 fails the smoke test: the invocation or fixture is invalid, or at least one probe was undecided. On exit 1, inspect the mismatch to separate model behavior from a probe or parser problem; a mismatch alone is not a smoke-test failure. The summary must show the installed OpenCode version and the requested model; inspect the kept positive and negative transcripts before deleting the probe directories.

## Verify

Workspace-wide checks live in `../AGENTS.md`.

## Layout

- `src/description_trigger/` — package source.
- `tests/` — standard-library `unittest` suite.
- `smoke/` — synthetic skill and cases for the real OpenCode smoke test.
