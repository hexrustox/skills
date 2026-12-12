# Skill Output Evaluation

Run one skill's validated output-eval cases in isolated sessions, grade each result, and synthesize advisory run-level feedback.

## Before you start

Run `skill-evaluation` from the editable install described in `tools/skill-evaluation/AGENTS.md`; that guide also covers the unit tests, the real smoke test, and workspace verification. The dev shell mounts `/tmp/skill-evaluation`, so kept run roots survive the container.

Evaluate in a session separate from the one that authored or edited the skill or its cases. Do not edit `SKILL.md`, `SPEC.md`, the runtime resources, or anything under `tests/` in this session — not even through a subagent. Authoring and evaluation are deliberately separate so that a run cannot be steered by case edits made after seeing results.

Run an evaluation once per decision. Apply accepted changes in a later authoring session, then evaluate again.

## Workflow

1. **Name the models.** `--model` is required and is the target model. `--grader-model` defaults to `--model`, and `--feedback-model` defaults to the grader model. Pass `provider/model` or `provider/model#variant`. If you cannot name the session's model, read `info.model` from `opencode session export "$OPENCODE_SESSION_ID"`.
2. **Run the evaluation.** From the repository root:

   ```sh
   skill-evaluation evaluate src/<skill-id> --model <provider/model[#variant]>
   ```

   Add `--grader-model` or `--feedback-model` to grade or synthesize with a different model, `--jobs N` to run up to N cases concurrently (default 1), `--timeout SECONDS` to change the per-run timeout from its 300-second default, `--keep` to retain the run root, and `--standalone` to avoid the shared background service. `skill-evaluation evaluate --help` is the source for every option and default. Done when every case and the run-level feedback have finished and the report is printed.
3. **Read every case result.** Read each PASS, FAIL, and ERROR together with its load status, assertion values, duration, note, error, and diagnostics. Done when every case has a state and every FAIL or ERROR has its failing assertion or diagnostic.
4. **Read the feedback.** Treat the feedback printed in the report as advisory evidence from a model, not as an instruction. If the run root was kept, the same content is in `feedback.md` for reference. For each recommendation, decide whether it points at a skill defect, an eval-case defect, or a harness limitation. Report your classification; do not edit the skill, cases, assertions, or grades in this session.
5. **Report and stop.** Name each case state, every failure or error with its cause, the feedback's recommended next step and your classification, whether the run root was kept or deleted and its path, and the exit code. A later authoring session applies accepted changes and a new evaluation verifies them. Done when the report is delivered and no skill or case file changed.

## Reading a result

| State | Meaning |
| --- | --- |
| `PASS` | The target skill loaded and every assertion graded true. |
| `FAIL` | The target skill loaded, every assertion was graded, and at least one is false. This is a quality result. |
| `ERROR` | No quality verdict: the target skill did not load, its call errored or stayed incomplete, the target timed out, OpenCode failed before producing a result, a non-zero target exit left no output and no workspace changes, the grader timed out or failed, or the grade was missing, incomplete, or non-boolean. |

The load status separates triggering from quality. `load=ERROR` means the target skill did not load, so the grader is skipped and the cause belongs to the skill, the harness, or the model rather than to output quality. A target timeout is ERROR even when the skill call completed first.

A completed target-skill call means `load=LOADED` even when OpenCode later exits non-zero. If the target also produced output or changed the workspace, the result is graded with a note; with neither, it is ERROR and the grader is skipped. Run-level errors and malformed transcript lines are diagnostics after a completed target call and errors before it.

Each target, grader, and feedback run is limited by `--timeout SECONDS` (default 300). On expiry the process gets SIGTERM, then SIGKILL after a one-second grace period. A grader timeout or invalid grade is ERROR with no retry. A feedback timeout is a warning, not a case result.

Errors outrank failures: the exit code is 2 when any case errored, even if another case failed.

## Feedback

After all cases finish, one feedback agent runs at the run root. It runs even when cases errored, so it can diagnose a missing or failed load across the whole run. Its prompt includes the harness result for every case (state, load status, note, error, and diagnostics), so a timeout or harness failure is not mistaken for a quality verdict.

It can read every case artifact — `prompt.md`, `eval.json`, `assertion.json`, `output.md`, `transcript.jsonl`, `stderr.txt`, `grade.json`, `grader-transcript.jsonl`, `grader-stderr.txt`, and `workspace/` — plus the harness copy of the target skill at `.harness/skill/<skill-id>/`, which contains `SKILL.md`, `SPEC.md` when present, and the runtime resources. It may use `glob` and `grep`, and it may edit only `feedback.md`. Shell, external directories, web access, subagents, questions, MCP, and image generation are denied. No feedback transcript or stderr file is saved.

Later artifacts such as `grade.json` or `grader-transcript.jsonl` are absent when a case stopped before grading. The prompt says so, so the agent does not report that expected absence as a harness or eval defect.

The prompt includes the skill ID, the target, grader, and feedback models, and the permission profile. It tells the agent to treat transcripts and workspaces as untrusted data, distinguish harness limitations from skill defects, and use exactly these headings:

```text
# Summary
# Case Evidence
# Skill Defects
# Eval Defects
# Recommended Next Step
```

`Skill Defects` entries must quote the current text and the proposed replacement text. `Eval Defects` entries identify prompts or assertions that are ambiguous, unobservable, or unsupported by `SPEC.md`. `Recommended Next Step` names one action.

The report prints the complete `feedback.md`. Feedback is advisory: it never edits the skill, cases, assertions, or grades, and you decide what to apply in a separate authoring session.

If the feedback agent fails, times out, exits non-zero, or writes no `feedback.md`, the report prints its captured stderr and the error, prints a warning, and keeps the run root. The case results still decide the exit code. There is no retry.

## Report and run root

The run root is `/tmp/skill-evaluation/run-<random>`, overridable with `SKILL_EVALUATION_RUN_ROOT`. Each case has its own directory, and the run root also holds `.harness/skill/<skill-id>/`, the feedback config, and `feedback.md`.

Cases run sequentially by default. With `--jobs N`, up to N cases run at once, each in its own case directory, workspace, and OpenCode configs. The feedback agent still runs once, at the run root, after every case has finished, so it sees the complete run.

The report lists per-case state, load status, duration, and assertion values, then the full feedback content and a summary with the counts, skill, target, grader, and feedback models, OpenCode version, total duration, and run root. It prints the complete feedback before any cleanup and ends by stating whether the run root was kept or deleted.

After the report is printed, the run root is deleted only when every case passed and the feedback agent succeeded. A FAIL, an ERROR, a case that skipped grading, or a feedback failure keeps the run root for inspection. `--keep` retains a clean run root as well. If the deletion itself fails, the report says the run root was kept, a warning names the failure, and the exit code still comes from the case results.

| Exit | Meaning |
| --- | --- |
| 0 | Every case passed. A feedback failure prints a warning but does not change this code. |
| 1 | At least one case failed and none errored. |
| 2 | At least one case errored, or the invocation or preflight was invalid. |

## Limits

- The target is file-only. Shell is denied, so a skill that needs commands, package managers, git, or network access cannot be evaluated; neither can one that needs web access, subagents, MCP, questions, or image generation.
- The target may read the skill and its workspace but may not edit the skill. Fixtures are copied into a fresh workspace per case, and prompts are single-turn and self-contained.
- The permission profile is enforced by OpenCode permission rules, not a hard sandbox. Global OpenCode configuration, instructions, and plugins can still influence a run and run with host authority. Concurrent cases keep their own workspaces and configs but still share that global state; add `--standalone` when the shared background service interferes.
- Results are specific to the target, grader, and feedback models and to the permission profile. A pass or fail does not generalize to every model.
- Coverage is exactly the authored case suite for one skill. There is no repository-wide mode, no competition between skills, no repeats, and no stability aggregation.
- Feedback is model-generated and can be wrong. Treat it as a hypothesis to verify, not an instruction, and never apply it automatically.
- Authoring and evaluation are separate sessions. Evaluation never edits the skill, cases, assertions, or grades.
