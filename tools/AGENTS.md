# tools

uv workspace for this repo's standard-library Python CLIs. Keep one `uv.lock` at this root; every package shares it. After changing a console entry point or package metadata, rerun `uv tool install --editable .` in that package directory.

The shared **OpenCode adapter** (`opencode-adapter`) is the sole owner of **role** preparation and **role run** execution for both tools: role naming and configuration writing, process launch, timeout cleanup, version reading, **OpenCode transcript** reading, and **permission profile** composition. Each tool declares its **role**s — working directory, role description, and permission intent; the adapter validates and composes permission intent into OpenCode permission rules. OpenCode permission rules are not a hard sandbox: symlinks are a limitation of OpenCode permission rules, not a sandbox guarantee.

The shared **skill-staging** (`skill-staging`) package owns runtime-skill staging: copying or linking `SKILL.md` and any existing runtime resource directories (`references/`, `scripts/`, `assets/`, `agents/`) while rejecting symlinked manifests, symlinked runtime resources or descendants, and non-directory runtime entries, with linking also rejecting a missing or non-regular manifest. It exposes separate `stage_runtime_skill` (copying with file modes preserved and excluding `SPEC.md`, `tests/`, loose files, and unknown directories), `stage_skill_with_spec` (copying `SPEC.md` when present), and `link_runtime_skill` (materialising a real destination directory with relative symlinks to runtime entries), and depends only on the Python standard library. **output-eval** stages target workspaces with the runtime-only operation and harness copies with the with-spec operation; **description-trigger** stages each probe with the runtime-only operation.

The **package-skill** (`package-skill`) package owns packaging runtime skills from the repository root: it resolves the repository root, selects one single-segment skill name or discovers every immediate child directory of `src/` containing `SKILL.md` in sorted order through `--all`, validates source/destination containment, stages each package in a sibling temporary directory through `link_runtime_skill`, and atomically swaps it into `skills/<name>/` without following an existing destination link. It depends on `skill-staging` and otherwise only the Python standard library. The command does no frontmatter, naming, metadata, or trigger-test validation; it reports successful packages on stdout, writes `error:` lines to stderr, and exits 0 on success, 1 for staging or replacement failures (including any per-skill failure under `--all`), and 2 for invocation, root, or path-containment errors before packaging starts. `--all` is mutually exclusive with a skill name, continues after individual failures while exiting 1 if any skill fails, and treats an empty selection as a successful no-op that prints `Packaged 0 skills` on stdout. Run `package-skill <skill-name>` or `package-skill --all` from the repository root; see `docs/agents/writing-skills.md` for the distribution layout, live-link behavior, and compatibility limits.

The shared **skill-repeats** (`skill-repeats`) package owns repeat planning: positive whole-number count parsing and validation for repeat and job counts, flat case-then-repeat expansion with 1-based repeat entries and generated directory names, rejection of generated directory-name collisions with one shared message, resolution of worker counts for jobs and parallel modes, rejection of conflicting parallel and jobs choices, and one shared planning error type. It depends only on the Python standard library. **description-trigger** and **output-eval** depend on it: each CLI uses its positive-count validation while keeping local flags, defaults, mutual exclusion, and help text; each evaluation plans before reading the OpenCode version or creating a run root, passes planned entries into probe setup or layout, and keeps local result models and reports.

The shared **skill-report** (`skill-report`) package owns evaluation report composition through immutable data values and one `format_report` seam: ordered sections, canonical common summary fields, tool-specific summary rows in caller order, one-line `Warning:` lines rendered before `Summary`, and the terminal `Run root: <path> (kept|deleted)` row. It depends only on the Python standard library. A tool using the seam keeps its local evaluation-result model and maps it to the shared report values through a thin adapter, finishing cleanup before rendering one complete stdout report. **description-trigger** and **output-eval** compose their reports through this seam and keep report warnings in that stdout report; stderr remains for invocation and preflight errors.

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
uv run pytest output-eval/tests/test_cli.py::CliSmokeTest::test_help_runs_from_outside_the_project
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
