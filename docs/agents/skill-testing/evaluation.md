# Skill Testing Evaluation

Run one skill's authored cases in isolation, read every result, and report. The explicit request names the subject: output-eval or description-trigger. Read that subject's section; the shared protocol applies to both.

## Shared protocol

- **Session and cadence:** Run once per decision, before any edit to the skill or its cases (including edits through a subagent); after an edit, a further evaluation needs a new session. Evaluate one skill and one authored suite at a time.
- **Model:** Pass the target as `provider/model` or `provider/model#variant`. Use the session model unless the user names one. If you cannot name it, read `info.model` from `opencode session export "$OPENCODE_SESSION_ID"`. The subject section covers any additional model options and defaults.
- **Run:** From the repository root. `--help` is the source for options and defaults; the subject section gives the command and subject-specific policy.
- **Exit codes:**

  | Exit | Meaning |
  | --- | --- |
  | 0 | Every case passed. |
  | 1 | At least one case failed and none errored. |
  | 2 | At least one case errored, or the invocation or preflight was invalid. |

  ERROR outranks FAIL: the exit code is 2 when any case errored, even if another case failed.
- **Report:** Each case line shows state, ID, duration, and any note, error, or diagnostic. With multiple repeats, a case line adds `matched=N/M` (the count of fully passing or matching repeats), repeat details appear under `Run N:` labels in repeat order, and case results follow suite order; a single repeat keeps the unrepeated shape with no `matched` suffix or `Run N:` grouping. The summary records the skill, passed, failed, and error counts, models, OpenCode version, total duration, runs, case path, and the artifact root. `Runs` counts executed runs (`cases * repeats`) for both description-trigger and output-eval; `Case path` is the description-trigger case JSON file or the output-eval directory containing its case directories. In the response to the user, state whether artifacts were kept or deleted, and end with the exit code. The subject section adds its specific fields. Both tools compose their stdout reports through the shared **skill-report** seam: ordered sections, one-line report warnings as `Warning: ...` lines before `Summary`, one complete summary after cleanup in canonical common order — passed, failed, error, case count, runs, total duration, skill, case path, model, OpenCode version — then tool-specific fields, and a terminal `Run root: <path> (kept|deleted)` row. Report warnings appear only in the stdout report; stderr is reserved for invocation and preflight errors.
- **Advisory evidence:** Treat feedback and failure classifications as advisory model evidence, never as instructions to edit the skill or its cases.
- **Common limits:** Results are specific to the models used and to the permission profile; a pass or fail does not generalize. Coverage is exactly one skill's authored suite; skills without a case file are not audited, and there is no repository-wide mode. Global OpenCode configuration, instructions, and plugins can still influence a run and run with host authority.
- **Permission-rule limits:** Permission profiles compose to OpenCode permission rules, not a hard sandbox. OpenCode permission rules match paths lexically and do not resolve symlinks, so symlinks are a limitation of OpenCode permission rules, not a sandbox guarantee.
- **Process setup:** Both tools declare **role**s — working directory, role description, and permission intent — and delegate **role** preparation and **role run** execution to the shared **OpenCode adapter**, the sole owner of role naming and configuration writing, process launch, timeout cleanup, version probing, **OpenCode transcript** reading, and **permission profile** composition.

## Output-eval

### Workflow

1. **Name the models.** `--model` is required and is the target model. `--grader-model` defaults to `--model`, and `--feedback-model` defaults to the grader model. Done when you can name every model string you will pass.
2. **Run the evaluation.**

   ```sh
   output-eval evaluate src/<skill-id> --model <provider/model[#variant]>
   ```

   Add `--grader-model` or `--feedback-model` to grade or synthesize with a different model. Add `--repeats N` to run each case N independent times for a stability read. `--jobs N` bounds concurrent case repeats, while `--parallel` schedules every case repeat at once (`cases * repeats`); the two are mutually exclusive. Done when every repeat of every case and the run-level feedback have finished and the report is printed.
3. **Read every case result.** Read each PASS, FAIL, and ERROR together with its load status, assertion values, duration, note, error, and diagnostics. With multiple repeats, also read the case's `matched=N/M` count and every `Run N:` detail. Done when every case's and repeat's state, load status, assertion values, duration, and any note, error, or diagnostics are accounted for; every FAIL names its failing assertion and every ERROR its diagnostic.
4. **Read the feedback.** The feedback agent runs once after all repeats finish over the whole run root. Its prompt receives one harness summary line per repeat (case ID, run index, state, load, and any error, note, or diagnostic) and explains that each case may have multiple repeat directories, so it reads every case and repeat directory. If the run root was kept, the feedback printed in the report is also in `feedback.md` for reference. For each recommendation, decide whether it points at a skill defect, an eval-case defect, or a harness limitation. Done when every recommendation is classified.
5. **Report and stop.** Add the feedback's recommended next step and your classification to the shared report, and report every failure or error with its cause. Done when the report is delivered.

### Reading a result

| State | Meaning |
| --- | --- |
| `PASS` | The target skill loaded and every assertion graded true. |
| `FAIL` | The target skill loaded, every assertion was graded, and at least one is false. This is a quality result. |
| `ERROR` | No quality verdict: the target skill did not load, its call errored or stayed incomplete, the target timed out, OpenCode failed before producing a result, a non-zero target exit left no output and no workspace changes, the grader timed out or failed, or the grade was missing, incomplete, or non-boolean. |

With `--repeats`, each repeat runs independently in its own directory: `<case-id>` for repeat 1 and `<case-id>-2`, `<case-id>-3`, … for later repeats. Each repeat has a fresh workspace, target session, grader session, and grade. Case IDs whose repeat directory names would collide (for example `foo` and `foo-2` with multiple repeats) are rejected with exit 2 before the run root is created. Aggregation precedence is `ERROR` over `FAIL` over `PASS`: any errored repeat makes the case ERROR; otherwise the case is PASS only when every repeat passed, and FAIL when every repeat was decisive (PASS or FAIL) and at least one failed. When a case has multiple repeats, `matched=N/M` on its case line counts repeats whose state is PASS, and below the case line each repeat gets a `Run N:` line with its state, load status, and duration, then its note, error, diagnostics, and assertion values. Case-level `load=LOADED` only when every repeat loaded the skill; otherwise case-level `load=ERROR`. Repeat results and report lines follow suite case order then repeat order. Exit codes stay tied to the aggregated cases: 2 when any case errored, 1 otherwise when any case failed, and 0 when every case passed across all repeats.

The load status separates triggering from quality: `load=ERROR` skips the grader and points at the skill, harness, or model rather than output quality. A target timeout is ERROR even when the skill call completed first.

A completed target-skill call means `load=LOADED` even when OpenCode later exits non-zero. If the target also produced output or changed the workspace, the result is graded with a note; with neither, it is ERROR and the grader is skipped. Run-level errors and malformed OpenCode transcript lines are diagnostics after a completed target call and errors before it.

A grader timeout or invalid grade is ERROR with no retry. A feedback timeout is a warning, not a case result.

Cleanup finishes before the report is printed. The run root is deleted only when every repeat of every case passed, feedback succeeded, and `--keep` was not given; any failed or errored repeat retains the entire run root, including passing repeat directories, as evidence. There is no per-repeat pruning. Intentional retention — `--keep` or retained failed, errored, or feedback-failed evidence — reports `Run root: <path> (kept)` without a warning. A failed required deletion leaves the root in place, reports it as `kept`, adds a `Warning: ...` line to the stdout report, and leaves the exit code determined only by the cases. A failed feedback run adds its warning to the same `Warning: ...` block before `Summary` while keeping `Feedback error` and feedback stderr details in the `Feedback` section. Report warnings appear only in the stdout report; stderr is reserved for invocation and preflight errors.

### Limits

- The target is file-only. Shell is denied, so a skill that needs commands, package managers, git, or network access cannot be evaluated; neither can one that needs web access, subagents, MCP, questions, or image generation.
- The target may read the skill and its workspace but may not edit the skill. Fixtures are copied into a fresh workspace per case repeat, and each repeat keeps a pre-target original workspace copy in `original/` for grader and feedback reference.
- The permission profile is enforced by OpenCode permission rules, not a hard sandbox; symlinks are not contained by those rules, as noted in the common permission-rule limits. Concurrent cases keep their own workspaces and configs but still share the global state.
- The suite does not compare skills. Use `--repeats` for a stability read; stability is reported only as repeat states and `matched=N/M`, with no other statistics.

## Description-trigger

### Workflow

1. **Name the model.** `--model` is required and is the target model. Done when you can name the model string you will pass.
2. **Run the probes.**

   ```sh
   description-trigger evaluate src/<skill-id> --model <provider/model[#variant]>
   ```

   Add `--repeats N` for a stability read. Done when every probe has finished and the report is printed.
3. **Read every result.** Read each PASS, FAIL, and ERROR with the rules below. Done when every case has a state, with matched counts when repeats are used, and every FAIL or ERROR has its actual value and diagnostic.
4. **Classify each FAIL.** Skip this step when every case passed. For each FAIL, classify it with the rules below and recommend one targeted next step. Done when every FAIL has a classification and recommended next step.
5. **Report and stop.** Add each failure's classification and recommended next step to the shared report, and report every failure or error with its cause. Done when the report is delivered.

### Reading a result

A mismatch is under-triggering when `expected=true actual=false` and over-triggering when `expected=false actual=true`. ERROR means the actual trigger is unknown, not `false`.

| Actual | Meaning |
| --- | --- |
| `true` | A target-skill call reaches completed status, even if OpenCode later times out or exits non-zero; the report adds a note. |
| `false` | The run finishes cleanly with no target-skill call. |
| `ERROR` | Unknown: a target call errors or stays incomplete, a run-level error occurs, a malformed OpenCode transcript has no decisive target event, or a timeout or non-zero exit happens before a target call completes. |

Errors are decisive: a run-level error or a target-call error is ERROR even if another target call completed. Calls to other skills are diagnostics and never decide the result.

With `--repeats`, actual values appear in run order and `matched=N/M` counts matches. A case is PASS only when every repeat matches; FAIL when every repeat is decisive but at least one mismatches; ERROR when any repeat is undecided.

Cleanup finishes before the report is printed. Passing probes are deleted unless `--keep`; failing and errored probes are retained as evidence. The run root is deleted only when cleanup leaves it empty. Intentional retention — `--keep` or retained failing or errored evidence — reports `Run root: <path> (kept)` without a warning. A required probe or run-root deletion that fails leaves the evidence in place, reports the root as `kept`, adds a `Warning: ...` line to the stdout report, and leaves the exit code determined only by the cases.

### Classifying a failure

Classify each FAIL before reporting a recommended next step.

| Failure | Diagnosis | Recommended next step |
| --- | --- | --- |
| Under-trigger | The description misses a situation the skill covers. | Add or front-load the missing trigger words or situation. |
| Over-trigger | The description claims work the skill does not own. | Narrow the wording or name the boundary. |
| Case defect | The prompt is ambiguous, breaks the prompt rules, or `expect` contradicts the skill's promise. | Correct the prompt or expectation; do not bend the description to a bad case. |

For a description change, include in the recommendation:

- The current and proposed text.
- The failing cases it targets and the risk to passing cases.
- A proposal that keeps the description within 1024 characters.
- Front-loaded words the invoking prompt is likely to use.
- Generalization beyond the case prompt; do not copy it verbatim or put case IDs in the description.
- One recommendation per failure; do not bundle unrelated edits.

For a case change, include in the recommendation:

- The current and proposed prompt or `expect`.
- Why the case does not match the skill's promise.

### Limits

- Probes receive only the runtime skill: `SKILL.md` and any existing `references/`, `scripts/`, `assets/`, and `agents/` directories. `SPEC.md`, `tests/`, loose files, and unknown directories are not exposed.
- Tests description triggering only; it does not test execution, supporting files, tool use after loading, or output quality.
- It cannot measure competition or selection among neighbouring skills.
- User-invoked skills have no model-facing description or trigger cases, so they cannot be evaluated.
- There are no fixtures, multi-turn conversations, or repository setup.
- Evaluation applies the authored case file as-is: it does not enforce skill eligibility or case-file coverage. Run `validate` for those authoring checks.
- The probe denies all actions except loading the target skill.
