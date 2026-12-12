# skill-evaluation

Standard-library Python CLI that validates skill output evaluation cases, runs them against an isolated target agent, grades the results, and synthesizes run-level feedback. It has no runtime dependencies; `uv_build` is build-time only. The package is a member of the `tools/` uv workspace; `../uv.lock` is the only lock file.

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

`skill-evaluation evaluate <skill-dir> --model <provider/model[#variant]>` validates the cases with an optional `SPEC.md`, then runs each case's target in a fresh workspace. It copies mapped fixtures and runtime skill resources into the workspace, writes `transcript.jsonl`, `stderr.txt`, and `output.md`, and reports whether the target skill loaded. After a successful load it runs one fresh grader session against `prompt.md`, `output.md`, the workspace, `assertion.json`, and a null `grade.json` template, then validates the booleans the grader wrote. `--grader-model` overrides the grader model and defaults to `--model`. `--jobs N` runs up to N cases concurrently, each in its own case directory, workspace, and OpenCode configs; it defaults to 1. After all cases it runs one run-level feedback agent with `read`, `glob`, and `grep` over all case artifacts and a harness copy of the skill, and a single edit target of `feedback.md`; `--feedback-model` overrides its model and defaults to the grader model.

`--timeout SECONDS` limits each target, grader, and feedback run and defaults to 300. On expiry the run receives SIGTERM, has a one-second grace period, then receives SIGKILL. A target timeout, a missing or failed skill load, and a non-zero target exit with no output and no workspace changes are ERROR and skip the grader; the feedback agent still runs and receives the harness state. A non-zero target exit after a load with output or workspace changes is graded with a note. A grader timeout or invalid grade is ERROR with no retry. The report gives each case PASS, FAIL, or ERROR with assertion-level results, load status, duration, note, error, diagnostics, models, OpenCode version, total duration, and the run root, then prints the complete `feedback.md`. A feedback failure or timeout prints its captured stderr and a warning, keeps the run root, and does not change the case-based exit code. Exit 0 means every case passed, 1 means at least one assertion failed, and 2 means invalid input or any case error; ERROR outranks FAIL.

Each invocation creates `/tmp/skill-evaluation/run-<random>`; `SKILL_EVALUATION_RUN_ROOT` overrides the root. After the report is printed, a clean all-pass run with successful feedback is deleted unless `--keep` is passed. Any FAIL, ERROR, skipped grader, or feedback failure keeps the run root automatically, and the report states whether it was kept or deleted with its path. If deletion fails, the report says kept, prints a warning, and still returns the case-based exit code. There is no cleanup command, repeat option, or latest symlink. Add `--standalone` to avoid the shared background service.

## Unit tests

```sh
uv run python -m unittest discover -s tests -v
```

## Workspace verify

Before finishing, run the workspace-wide ruff, formatting, and ty checks in `../AGENTS.md`.
