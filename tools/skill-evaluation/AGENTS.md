# skill-evaluation

Standard-library Python CLI that validates skill output evaluation cases and runs them against an isolated target agent. It has no runtime dependencies; `uv_build` is build-time only. The package is a member of the `tools/` uv workspace; `../uv.lock` is the only lock file.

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

`skill-evaluation evaluate <skill-dir> --model <provider/model[#variant]>` validates the cases with an optional `SPEC.md`, then runs each case's target in a fresh workspace. It copies mapped fixtures and runtime skill resources into the workspace, writes `transcript.jsonl`, `stderr.txt`, and `output.md`, and reports whether the target skill loaded. After a successful load it runs one fresh grader session against `prompt.md`, `output.md`, the workspace, `assertion.json`, and a null `grade.json` template, then validates the booleans the grader wrote. `--grader-model` overrides the grader model and defaults to `--model`. The report gives each case PASS, FAIL, or ERROR with assertion-level results, load status, duration, models, OpenCode version, and the run root. Exit 0 means every case passed, 1 means at least one assertion failed, and 2 means invalid input, a load error, a grader error, or an invalid grade. Each invocation creates `/tmp/skill-evaluation/run-<random>` and keeps it; `SKILL_EVALUATION_RUN_ROOT` overrides the root. Add `--standalone` to avoid the shared background service.

## Unit tests

```sh
uv run python -m unittest discover -s tests -v
```

## Workspace verify

Before finishing, run the workspace-wide ruff, formatting, and ty checks in `../AGENTS.md`.
