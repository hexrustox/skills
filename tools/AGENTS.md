# tools

uv workspace for this repo's standard-library Python CLIs. Keep one `uv.lock` at this root; every package shares it. After changing a console entry point or package metadata, rerun `uv tool install --editable .` in that package directory.

```text
tools/
├── description-trigger/  # test whether skill descriptions trigger; CLI and eval harness
├── opencode-adapter/     # shared OpenCode role prep, runs, transcripts, and permission rules (not a sandbox)
├── output-eval/          # validate and evaluate skill outputs; CLI
├── package-skill/        # package runtime skills under skills/; CLI
├── skill-repeats/        # shared repeat-count and concurrency planning
├── skill-report/         # shared evaluation report composition and formatting
└── skill-staging/        # shared runtime-skill staging
```

## Verify

From this directory, run the workspace checks:

```sh
uv run ruff check .
uv run ruff format --check .
uv run ty check
```

From this directory, run every package's unit tests in parallel:

```sh
uv run pytest -n auto
```

Use `-n <workers>` to bound the worker count, or run plain `uv run pytest` for a single process. To run one package's tests, name its test directory, for example:

```sh
uv run pytest output-eval/tests
```

To run one test file or one test item with ordinary pytest targeting, for example:

```sh
uv run pytest -v output-eval/tests/test_validate.py
uv run pytest output-eval/tests/test_cli.py::test_help_runs_from_outside_the_project
```

Done when the checks and every changed package's tests pass.

## Real smoke test

Run after changing OpenCode adapter or probe setup, OpenCode transcript parsing, workspace setup, permission configs, grading, feedback, or report logic. The unit suites use a fake `opencode`; these tests launch the real one. Pass the `low` variant of this session's model when available, otherwise the model itself, unless the user names one, as `provider/model[#variant]`.

### description-trigger

From `description-trigger/`, the checked-in `smoke/demo-uppercase` skill is the fixture:

```sh
description-trigger validate smoke/demo-uppercase

description-trigger evaluate smoke/demo-uppercase \
  --model <provider/model[#variant]> \
  --keep
```

Exit 0 passes. On exit 1, inspect the mismatch: a model-behavior mismatch still passes the smoke test, while a probe or parser defect fails it. Exit 2 fails: the invocation, fixture, or OpenCode setup is invalid, or a probe is undecided. Done when the summary names the OpenCode version and requested model and you have inspected the kept positive and negative transcripts under the reported run root's `<case-id>` directories; remove that run root afterward.

### output-eval

From `output-eval/`, the checked-in `smoke/demo-uppercase` skill is the fixture:

```sh
output-eval validate smoke/demo-uppercase

output-eval evaluate smoke/demo-uppercase \
  --model <provider/model[#variant]> \
  --keep
```

Exit 0 with `PASS uppercase-input load=LOADED` and no feedback warning passes. On exit 1, inspect the failed assertion: a model-quality miss still passes the smoke test, while a grader that rejects a clearly satisfied assertion is a harness defect. Exit 2 fails: the invocation, fixture, or OpenCode setup is invalid, or a case errored. A feedback warning keeps the run root and is a defect even though the case-based exit code stays 0. Done when the summary names the OpenCode version and requested model and you have inspected the kept `output.md`, `grade.json`, `grader-transcript.jsonl`, `feedback.md`, and transcript under the reported run root's `<case-id>` directory; remove that run root afterward.
