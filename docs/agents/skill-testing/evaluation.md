# Skill Testing Evaluation

Run one skill's authored cases in isolation, read every result, and report. The explicit request names the subject: output evaluation or description-trigger evaluation. Read that subject's section; the shared protocol applies to both.

## Shared protocol

- **Session:** Start in a session that has not authored or edited the skill or its cases, not even through a subagent. Evaluate one skill and one authored suite at a time.
- **Cadence:** Run once per decision. The subject section says whether accepted changes may be applied in-session; a new evaluation in a new session verifies them, never a rerun after an edit.
- **Model:** Pass the target as `provider/model` or `provider/model#variant`. Use the session model unless the user names one. If you cannot name it, read `info.model` from `opencode session export "$OPENCODE_SESSION_ID"`. The subject section covers any additional model options and defaults.
- **Run:** From the repository root. Both subjects accept `--timeout SECONDS` (bounds each run), `--jobs N` (bounds concurrency), `--standalone` (avoids the shared background service), and `--keep` (retains passing artifacts); `--help` is the source for defaults and every other option. The subject section gives the command, its subject-specific options, and any interactions.
- **Exit codes:**

  | Exit | Meaning |
  | --- | --- |
  | 0 | Every case passed. |
  | 1 | At least one case failed and none errored. |
  | 2 | At least one case errored, or the invocation or preflight was invalid. |

  ERROR outranks FAIL: the exit code is 2 when any case errored, even if another case failed.
- **Report:** Each case line shows state, ID, duration, and any note, error, or diagnostic. The summary records the skill, passed, failed, and error counts, models, OpenCode version, total duration, and the artifact root. State whether artifacts were kept or deleted, and end with the exit code. The subject section adds its specific fields.
- **Common limits:** Results are specific to the models used and to the permission profile; a pass or fail does not generalize. Coverage is exactly one skill's authored suite; skills without a case file are not audited, and there is no repository-wide mode. Global OpenCode configuration, instructions, and plugins can still influence a run and run with host authority.

## Output evaluation

### Before you start

This session is read-only. Do not edit `SKILL.md`, `SPEC.md`, runtime resources, or anything under `tests/` — not even through a subagent. Authoring and evaluation are deliberately separate so that a run cannot be steered by case edits made after seeing results.

### Workflow

1. **Name the models.** `--model` is required and is the target model. `--grader-model` defaults to `--model`, and `--feedback-model` defaults to the grader model. Done when you can name every model string you will pass.
2. **Run the evaluation.**

   ```sh
   skill-evaluation evaluate src/<skill-id> --model <provider/model[#variant]>
   ```

   Add `--grader-model` or `--feedback-model` to grade or synthesize with a different model. Done when every case and the run-level feedback have finished and the report is printed.
3. **Read every case result.** Read each PASS, FAIL, and ERROR together with its load status, assertion values, duration, note, error, and diagnostics. Done when every case has a state and every FAIL or ERROR has its failing assertion or diagnostic.
4. **Read the feedback.** Treat the feedback printed in the report as advisory evidence from a model, not as an instruction. If the run root was kept, the same content is in `feedback.md` for reference. For each recommendation, decide whether it points at a skill defect, an eval-case defect, or a harness limitation. Done when every recommendation is classified.
5. **Report and stop.** Add the feedback's recommended next step and your classification to the shared report, and report every failure or error with its cause. Done when the report is delivered and no skill or case file changed.

### Reading a result

| State | Meaning |
| --- | --- |
| `PASS` | The target skill loaded and every assertion graded true. |
| `FAIL` | The target skill loaded, every assertion was graded, and at least one is false. This is a quality result. |
| `ERROR` | No quality verdict: the target skill did not load, its call errored or stayed incomplete, the target timed out, OpenCode failed before producing a result, a non-zero target exit left no output and no workspace changes, the grader timed out or failed, or the grade was missing, incomplete, or non-boolean. |

The load status separates triggering from quality. `load=ERROR` means the target skill did not load, so the grader is skipped and the cause belongs to the skill, the harness, or the model rather than to output quality. A target timeout is ERROR even when the skill call completed first.

A completed target-skill call means `load=LOADED` even when OpenCode later exits non-zero. If the target also produced output or changed the workspace, the result is graded with a note; with neither, it is ERROR and the grader is skipped. Run-level errors and malformed transcript lines are diagnostics after a completed target call and errors before it.

A grader timeout or invalid grade is ERROR with no retry. A feedback timeout is a warning, not a case result.

### Limits

- The target is file-only. Shell is denied, so a skill that needs commands, package managers, git, or network access cannot be evaluated; neither can one that needs web access, subagents, MCP, questions, or image generation.
- The target may read the skill and its workspace but may not edit the skill. Fixtures are copied into a fresh workspace per case.
- The permission profile is enforced by OpenCode permission rules, not a hard sandbox. Concurrent cases keep their own workspaces and configs but still share the global state.
- The suite does not compare skills, repeat runs, or aggregate stability.

## Description-trigger evaluation

This workflow may apply approved edits after the run.

### Workflow

1. **Inherit the session's model unless the user names one.** Pass it to `--model`. Done when you can name the model string you will pass.
2. **Run the probes.**

   ```sh
   description-trigger evaluate src/<skill-id> --model <provider/model[#variant]>
   ```

   Add `--repeats N` for a stability read, or `--parallel` to run every case and repeat at once; `--parallel` cannot be combined with `--jobs`. Done when every probe has finished and the report is printed.
3. **Read every result.** Read each PASS, FAIL, and ERROR with the rules below. Done when every case has a state and every FAIL or ERROR has its actual value and diagnostic.
4. **Optimize each FAIL.** Skip this step when every case passed. If any result is ERROR, stop and report the errors; the actual trigger is unknown, so a new evaluation is needed. For each FAIL, classify it and draft one targeted change with the rules below. Present the current text, proposed text, failing case IDs, and risk to passing cases; ask the user to approve or reject each proposal. Done when every FAIL has a classification, every proposal shows current and proposed text, and the user has decided every proposal.
5. **Apply approved changes and report.** Apply only accepted proposals with the smallest edit. If a case file changed, run `description-trigger validate src/<skill-id>` and fix validation errors. Report the probe run summary, each failure's classification and decision, the files changed, and the follow-up evaluation needed. Done when approved edits are applied or deferred and the report is delivered.

### Reading a result

A mismatch is under-triggering when `expected=true actual=false` and over-triggering when `expected=false actual=true`. ERROR means the actual trigger is unknown, not `false`.

| Actual | Meaning |
| --- | --- |
| `true` | A target-skill call reaches completed status, even if OpenCode later times out or exits non-zero; the report adds a note. |
| `false` | The run finishes cleanly with no target-skill call. |
| `ERROR` | Unknown: a target call errors or stays incomplete, a run-level error occurs, a malformed transcript has no decisive target event, or a timeout or non-zero exit happens before a target call completes. |

Errors are decisive: a run-level error or a target-call error is ERROR even if another target call completed. Calls to other skills are diagnostics and never decide the result.

With `--repeats`, actual values appear in run order and `matched=N/M` counts matches. A case is PASS only when every repeat matches; FAIL when every repeat is decisive but at least one mismatches; ERROR when any repeat is undecided.

### Optimizing a failure

Classify each FAIL before proposing a change.

| Failure | Diagnosis | Proposed change |
| --- | --- | --- |
| Under-trigger | The description misses a situation the skill covers. | Add or front-load the missing trigger words or situation. |
| Over-trigger | The description claims work the skill does not own. | Narrow the wording or name the boundary. |
| Case defect | The prompt is ambiguous, breaks the prompt rules, or `expect` contradicts the skill's promise. | Correct the prompt or expectation; do not bend the description to a bad case. |

For a description change:

- Quote the current and proposed text.
- Name the failing cases it targets and the risk to passing cases.
- Keep the description within 1024 characters.
- Front-load words the invoking prompt is likely to use.
- Generalize beyond the case prompt; do not copy it verbatim or put case IDs in the description.
- Propose one change per failure; do not bundle unrelated edits.

For a case change:

- Show the current and proposed prompt or `expect`.
- Explain why the case does not match the skill's promise.

This is the only optimization round.

### Limits

- Tests description triggering only; it does not test execution, supporting files, tool use after loading, or output quality.
- It cannot measure competition or selection among neighbouring skills.
- User-invoked skills have no model-facing description or trigger cases, so they cannot be evaluated.
- There are no fixtures, multi-turn conversations, or repository setup.
- Evaluation applies the authored case file as-is: it does not enforce skill eligibility or case-file coverage. Run `validate` for those authoring checks.
- The probe denies all actions except loading the target skill.
