# tools

uv workspace for this repo's standard-library Python CLIs. Keep one `uv.lock` at this root; every package shares it. After changing a console entry point or package metadata, rerun `uv tool install --editable .` in that package directory.

The shared **OpenCode adapter** (`opencode-adapter`) is the sole owner of **role** preparation and **role run** execution for both tools: agent naming and configuration writing, process launch, timeout cleanup, version probing, **OpenCode transcript** reading, and **permission profile** composition. Each tool declares its **role**s — working directory, agent identity and description, and permission intent; the adapter validates and composes permission intent into OpenCode permission rules. OpenCode permission rules are not a hard sandbox: symlinks are a limitation of OpenCode permission rules, not a sandbox guarantee.

## Verify

From this directory, run the workspace checks:

```sh
uv run ruff check .
uv run ruff format --check .
uv run ty check
```

From this directory, run every package's unit tests in parallel:

```sh
uv run python run_tests.py
```

Use `-j` to bound the worker count and name package directories to narrow the run, for example `uv run python run_tests.py -j 2 output-eval`. For a single package with verbose output while debugging:

```sh
cd <package>
uv run python -m unittest discover -s tests -v
```

Done when the checks and every changed package's tests pass.

## Real smoke test

Run after changing OpenCode adapter or probe setup, OpenCode transcript parsing, workspace setup, permission configs, grading, feedback, or report logic. The unit suites use a fake `opencode`; these tests launch the real one. Pass this session's model unless the user names one, as `provider/model[#variant]`.

### description-trigger

From `description-trigger/`, the checked-in `smoke/demo-uppercase` skill is the fixture:

```sh
description-trigger validate smoke/demo-uppercase

description-trigger evaluate smoke/demo-uppercase \
  --model <provider/model[#variant]> \
  --keep
```

Exit 0 passes. On exit 1, inspect the mismatch: a model-behavior mismatch still passes the smoke test, while a probe or parser defect fails it. Exit 2 fails: the invocation, fixture, or OpenCode setup is invalid, or a probe is undecided. Done when the summary names the OpenCode version and requested model and you have inspected the kept positive and negative transcripts under `/tmp/skill-description-trigger/run-<random>/<case-id>`; remove that run directory afterward.

### output-eval

From `output-eval/`, the checked-in `smoke/demo-uppercase` skill is the fixture:

```sh
output-eval validate smoke/demo-uppercase

output-eval evaluate smoke/demo-uppercase \
  --model <provider/model[#variant]> \
  --keep
```

Exit 0 with `PASS uppercase-input load=LOADED` and no feedback warning passes. On exit 1, inspect the failed assertion: a model-quality miss still passes the smoke test, while a grader that rejects a clearly satisfied assertion is a harness defect. Exit 2 fails: the invocation, fixture, or OpenCode setup is invalid, or a case errored. A feedback warning keeps the run root and is a defect even though the case-based exit code stays 0. Done when the summary names the OpenCode version and requested model and you have inspected the kept `output.md`, `grade.json`, `grader-transcript.jsonl`, `feedback.md`, and transcript under `/tmp/output-eval/run-<random>/<case-id>`; remove that run directory afterward.
