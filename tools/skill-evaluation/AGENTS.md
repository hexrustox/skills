# skill-evaluation

Standard-library Python CLI that validates skill output evaluation cases, runs them against an isolated target agent, grades the results, and synthesizes run-level feedback. It has no runtime dependencies; `uv_build` is build-time only. The package is a member of the `tools/` uv workspace; `../uv.lock` is the only lock file.

Run the commands below from this directory.

## Install

```sh
uv tool install --editable .
```

The install is editable, so source edits take effect without reinstalling. Rerun only after changing the console entry point or package metadata.

## Workflows

Both are explicit-request workflows; do not mix them.

- **Author skill output eval cases:** `docs/agents/skill-evaluation/authoring.md`.
- **Evaluate a skill's output:** `docs/agents/skill-evaluation/evaluation.md`.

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

## Real smoke test

Run after changing workspace setup, permission configs, transcript parsing, grading, feedback, or the report. The unit suite uses a fake `opencode`; this test launches real OpenCode, so it needs network access and a configured provider.

Run this in the default dev shell after re-entering it, so the `skill-evaluation` wrapper and the `/tmp/skill-evaluation` mount from the current `flake.nix` are active. An OpenCode session that inherited the old shell must restart first.

Use a throwaway synthetic skill outside the repository. Do not commit it. From this directory:

```sh
mkdir -p /tmp/skill-evaluation
smoke=$(mktemp -d /tmp/skill-evaluation/smoke.XXXXXX)
skill="$smoke/capitalize-lines"
mkdir -p "$skill/tests/capitalize-input/files"

cat > "$skill/SKILL.md" <<'EOF'
---
name: capitalize-lines
description: Capitalize the first letter of every line in a text report.
---

# Capitalize Lines

Read the input file named in the request, capitalize the first letter of every line, and write the result to the output file named in the request. Preserve line order, punctuation, and everything after each first letter.
EOF

cat > "$skill/SPEC.md" <<'EOF'
# capitalize-lines

## Trigger

**Fire when:**
- the user asks to capitalize the first letter of every line in a report.

## Job

Read the named input file and write a copy with each line's first letter capitalized to the named output file.

## Non-goals

Does not change wording, punctuation, or line order, and does not summarize the report.
EOF

cat > "$skill/tests/capitalize-input/eval.json" <<'EOF'
{
  "prompt": "Capitalize the first letter of every line in input.txt and write the result to output.txt.",
  "files": {"input.txt": "input.txt"}
}
EOF

printf 'alpha beta\nsecond line\n' > "$skill/tests/capitalize-input/files/input.txt"

cat > "$skill/tests/capitalize-input/assertion.json" <<'EOF'
{
  "output-exists": "output.txt exists in the workspace.",
  "every-line-capitalized": "Every non-empty line in output.txt starts with an uppercase letter.",
  "words-and-order-preserved": "output.txt contains the same words as input.txt in the same line order."
}
EOF

skill-evaluation validate "$skill"
```

Validation must exit 0 and print `Cases: 1`.

Pass this session's model unless the user names one, in `provider/model[#variant]` form:

```sh
skill-evaluation evaluate "$skill" --model <provider/model[#variant]> --keep
```

The run passes on exit 0 with `PASS capitalize-input load=LOADED`. The kept run root contains the case directory with `grade.json` set to `true` for every assertion and `grader-transcript.jsonl`, plus a run-level `feedback.md` with the five required headings; the summary reports the target model and the OpenCode version.

Rerun the same command without `--keep`, note the new run root in the summary, and confirm the report says that second run root was deleted and its directory is gone.

To check FAIL, add an assertion the output cannot satisfy, such as `"ends-with-zebra": "output.txt ends with the word zebra."`, and rerun. The case must be `FAIL`, the exit code 1, and the run root kept. Remove the assertion afterward.

To check ERROR, rerun with `--timeout 0.001`. The target cannot finish, the case must be `ERROR`, the exit code is 2, and the run root is kept. The feedback run times out too and prints its warning; that is expected.

Inspect the kept case directories for `transcript.jsonl`, `output.md`, and, when the case reached grading, `grade.json` and `grader-transcript.jsonl`. `feedback.md` is run-level, at the run root; an ERROR case that skipped grading has no `grade.json`. Then remove the fixture:

```sh
rm -rf "$smoke"
```

## Workspace verify

From `tools/`, run the workspace checks:

```sh
uv run ruff check .
uv run ruff format --check .
uv run ty check
```

Then run the unit tests above from this package directory.
