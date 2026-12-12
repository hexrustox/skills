# skill-evaluation

Standard-library Python CLI that authors and runs skill output evaluations. It has no runtime dependencies; `uv_build` is build-time only. The package is a member of the `tools/` uv workspace; `../uv.lock` is the only lock file.

Run the commands below from this directory.

## Install

```sh
uv tool install --editable .
```

The install is editable, so source edits take effect without reinstalling. Rerun only after changing the console entry point or package metadata.

## Run

```sh
skill-evaluation --help
```

`--help` is the source for every subcommand, option, and default. Development fallback: `uv run skill-evaluation --help`.

`skill-evaluation validate <skill-dir>` checks one skill's eval cases without launching OpenCode. It requires `SKILL.md` and `SPEC.md`, treats every directory under `tests/` as a case, and ignores loose files there. It prints a summary and exits 0 on valid input or 2 on invalid input, naming the offending field or path.

## Unit tests

```sh
uv run python -m unittest discover -s tests -v
```

## Workspace verify

Before finishing, run the workspace-wide ruff, formatting, and ty checks in `../AGENTS.md`.
