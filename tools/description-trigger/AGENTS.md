# description-trigger

Standard-library Python CLI that tests whether a skill's description triggers when it should. It has no runtime dependencies; `uv_build` is build-time only. The package is a member of the `tools/` uv workspace; `../uv.lock` is the only lock file.

Run the commands below from this directory.

## Install

```sh
uv tool install --editable .
```

The install is editable, so source edits take effect without reinstalling. Rerun only after changing the console entry point or package metadata.

## Run

```sh
description-trigger --help
```

`--help` is the source for every subcommand, option, and default. Both `validate` and `evaluate` read `<skill-dir>/tests/description-trigger.json` unless `--cases` overrides it. Development fallback: `uv run description-trigger --help`.

Each evaluation creates `/tmp/skill-description-trigger/run-<random>` and one probe directory per case inside it. Repeats after the first add `-2`, `-3`, and so on. `DESCRIPTION_TRIGGER_PROBE_ROOT` overrides the root. A fully passing run removes its empty run directory unless `--keep` is used.

## Unit tests

```sh
uv run python -m unittest discover -s tests -v
```

## Real smoke test

Run after changing probe setup, transcript parsing, or report logic. This test uses the synthetic `smoke/demo-text-audit` skill and launches real OpenCode, so it needs network access and a configured provider; the unit suite never launches OpenCode.

Pass this session's model unless the user names one, in `provider/model[#variant]` form:

```sh
description-trigger validate smoke/demo-text-audit --cases smoke/description-trigger.json

description-trigger evaluate smoke/demo-text-audit \
  --cases smoke/description-trigger.json \
  --model <provider/model[#variant]> \
  --keep
```

The smoke test passes on exit 0. On exit 1, inspect the mismatch: a model-behavior mismatch still passes the smoke test, while a probe or parser defect fails it. Exit 2 means the smoke test failed: the invocation, smoke fixture, or OpenCode setup is invalid, or a probe is undecided. Confirm the summary reports the OpenCode version and requested model. Inspect the kept positive and negative transcripts under `/tmp/skill-description-trigger/run-<random>/<case-id>`, then remove the run directory.

## Workspace verify

Before finishing, run the workspace-wide ruff and ty checks in `../AGENTS.md`.
