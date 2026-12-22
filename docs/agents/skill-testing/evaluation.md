# Skill Testing Evaluation

Run one skill's authored cases in isolation, read every result, and report. The explicit request names the subject: output-eval or description-trigger. Read that subject's section; the shared protocol applies to both.

## Shared protocol

- **Session and cadence:** Run once per decision, before any edit to the skill or its cases (including edits through a subagent); after an edit, a further evaluation needs a new session. Evaluate one skill and one authored suite at a time.
- **Model:** Pass the target as `provider/model` or `provider/model#variant`. Use the session model unless the user names one. If you cannot name it, read `info.model` from `opencode session export "$OPENCODE_SESSION_ID"`. Output-eval adds grader and feedback model options.
- **Run:** From the repository root. `--help` is the source for options, defaults, and concurrency controls; the subject section gives the command and subject-specific policy.
- **Repeats:** `--repeats N` runs each case N independent times. A case is ERROR if any repeat is ERROR; otherwise FAIL if any repeat is FAIL; otherwise PASS. `matched=N/M` counts the repeats that met the case expectation, and a single repeat omits it and repeat detail grouping. Repeat results follow case order, then repeat order. Each subject defines what meeting the expectation means and how repeat details are rendered.
- **Exit codes:**

  | Exit | Meaning |
  | --- | --- |
  | 0 | Every case passed. |
  | 1 | At least one case failed and none errored. |
  | 2 | At least one case errored, or the invocation or preflight was invalid. |

- **Cleanup and warnings:** Cleanup finishes before the tool report is printed. Each subject states what is deleted. Intentional retention — `--keep` or evidence retained after a case or feedback failure — reports `Run root: <path> (kept)` without a retention warning. A failed required deletion leaves the root in place, reports it as `kept`, adds a `Warning: ...` line to the tool report, and leaves the exit code determined only by the cases. Tool report warnings appear only in the tool report; stderr is reserved for invocation and preflight errors.
- **Report:** The tool report lists each case with its state, ID, duration, and any note, error, or diagnostic; output-eval also prints load status. Its Summary records the skill, passed, failed, and error counts, models, OpenCode version, total duration, runs, case path, and run root. `Runs` counts executed runs (`cases * repeats`) for both subjects. `Case path` is the description-trigger case JSON file or the output-eval directory containing its case directories. The tool report ends with `Run root: <path> (kept|deleted)`. In your response, state whether artifacts were kept or deleted, and end with the exit code.
- **Advisory evidence:** Treat feedback, diagnoses, classifications, and recommendations as advisory evidence: verify each against the case results and artifacts, then mark it `refuted` (not supported), `immaterial` (supported but not significant enough to warrant a change), or `material` (significant enough to warrant a change). Recommend changes; edit the skill or cases only when the user asks.
- **Common limits:** Results are specific to the models used and to the permission profile; a pass or fail does not generalize. Coverage is exactly one skill's authored suite; skills without a case file are not audited, and there is no repository-wide mode. Global OpenCode configuration, instructions, and plugins can still influence a run and run with host authority.
- **Permission-rule limits:** Permission profiles compose to OpenCode permission rules, not a hard sandbox: rules match paths lexically and do not resolve symlinks.

## Output-eval

### Workflow

1. **Name the models.** `--model` is the target model. `--grader-model` and `--feedback-model` select a different grader or feedback model; `--help` lists defaults. Done when you can name every model string you will pass.
2. **Run the evaluation.**

   ```sh
   output-eval evaluate src/<skill-id> --model <provider/model[#variant]>
   ```

   Add `--grader-model` or `--feedback-model` to grade or synthesize with a different model. Add `--repeats N` to run each case N independent times for a stability read. Done when every repeat of every case and the run-level feedback have finished and the tool report is printed.
3. **Read every case result.** Read each PASS, FAIL, and ERROR together with its load status, assertion values, duration, note, error, and diagnostics, including each repeat when repeats are used. Done when every case's and repeat's state, load status, assertion values, duration, and any note, error, or diagnostics are accounted for; every FAIL names its failing assertion and every ERROR its diagnostic.
4. **Verify the feedback.** The feedback agent runs once after all repeats finish over the whole run root. If the run root was kept, the feedback printed in the tool report is also in `feedback.md` for reference. Check each claim against the case results and artifacts and mark it `refuted`, `immaterial`, or `material`. Done when every claim is marked with its basis.
5. **Report and stop.** In your response, give the next step you judge warranted by the material claims, naming any feedback recommendation you reject and why, and report every failure or error with its cause. Done when the response is delivered.

### Reading a result

| State | Meaning |
| --- | --- |
| `PASS` | The target skill loaded and every assertion graded true. |
| `FAIL` | The target skill loaded, every assertion was graded, and at least one is false. This is a quality result. |
| `ERROR` | No quality verdict: the target skill did not load, its call errored or stayed incomplete, the target timed out, OpenCode failed before producing a result, a non-zero target exit left no output and no workspace changes, the grader timed out or failed, or the grade was missing, incomplete, or non-boolean. |

With `--repeats`, each repeat runs independently in its own directory: `<case-id>` for repeat 1 and `<case-id>-2`, `<case-id>-3`, … for later repeats. Each repeat has a fresh workspace, target session, grader session, and grade. A repeat has the same states as a case; `matched=N/M` counts repeats whose state is PASS. Below each multi-repeat case line, every repeat gets a `Run N:` line with its state, load status, and duration, then its note, error, diagnostics, and assertion values. Case-level `load=LOADED` only when every repeat loaded the skill; otherwise case-level `load=ERROR`.

The load status separates triggering from quality: `load=ERROR` skips the grader and points at the skill, harness, or model rather than output quality. A target timeout is ERROR even when the skill call completed first.

A completed target-skill call means `load=LOADED` even when OpenCode later exits non-zero. If the target also produced output or changed the workspace, the result is graded with a note; with neither, it is ERROR and the grader is skipped. Run-level errors and malformed OpenCode transcript lines are diagnostics after a completed target call and errors before it.

A grader timeout or invalid grade is ERROR with no retry. A feedback timeout is a warning, not a case result.

The run root is deleted only when every repeat of every case passed, feedback succeeded, and `--keep` was not given; any failed or errored repeat retains the entire run root, including passing repeat directories, as evidence. A failed feedback run retains the root and adds a feedback warning; its error and stderr details remain in the Feedback section.

### Limits

- The target is file-only. Shell is denied, so a skill that needs commands, package managers, git, or network access cannot be evaluated; neither can one that needs web access, subagents, MCP, questions, or image generation.
- The target may read the skill and its workspace but may not edit the skill. Fixtures are copied into a fresh workspace per case repeat, and each repeat keeps a pre-target original workspace copy in `original/` for grader and feedback reference.
- Concurrent cases keep their own workspaces and configs but still share the global state.
- The suite does not compare skills. Stability is reported only as repeat states and `matched=N/M`; there are no other statistics.

## Description-trigger

### Workflow

1. **Name the model.** `--model` is required and is the target model. Done when you can name the model string you will pass.
2. **Run the probes.**

   ```sh
   description-trigger evaluate src/<skill-id> --model <provider/model[#variant]>
   ```

   Add `--repeats N` for a stability read. Done when every probe has finished and the tool report is printed.
3. **Read every result.** Read each PASS, FAIL, and ERROR with the rules below, including every repeat when `--repeats` is used. Done when every case and repeat has a state, with `matched=N/M` when repeats are used, and every FAIL or ERROR has its actual value and diagnostic.
4. **Verify each FAIL.** Check it against the prompt, run artifacts, and the skill's promise using the rules below, and mark the failure's implied defect `refuted`, `immaterial`, or `material`. Done when every FAIL has a verdict and its basis.
5. **Classify each material FAIL.** Skip this step when no FAIL is material. For each material FAIL, classify it with the rules below and recommend one targeted next step. Done when every material FAIL has a classification and one recommended next step; refuted and immaterial FAILs get no change recommendation.
6. **Report and stop.** In your response, report each FAIL with its verification judgment and cause, and each ERROR with its cause. For each material FAIL, include its classification and recommended next step. Done when the response is delivered.

### Reading a result

A mismatch is under-triggering when `expected=true actual=false` and over-triggering when `expected=false actual=true`. ERROR means the actual trigger is unknown, not `false`. Each case line includes `available=` naming the competitors advertised for that case in stable order.

| Actual | Meaning |
| --- | --- |
| `true` | A target-skill call reaches completed status, even if OpenCode later times out or exits non-zero; the report adds a note. |
| `false` | The run finishes cleanly with no target-skill call. |
| `ERROR` | Unknown: a target call errors or stays incomplete, a run-level error occurs, a malformed OpenCode transcript has no decisive target event, or a timeout or non-zero exit happens before a target call completes. |

Errors are decisive: a run-level error or a target-call error is ERROR even if another target call completed. Calls to other skills, including advertised competitors, are diagnostics and never decide the result: a competitor call error, incomplete call, or other non-completed status remains a diagnostic. Existing run-level and target-call error rules still apply.

With `--repeats`, a repeat is PASS when its actual value matches `expect`, FAIL when it mismatches, and ERROR when it is undecided; actual values appear in run order and `matched=N/M` counts the repeats that match. Repeat details stay on the case line, with no `Run N:` grouping.

Passing probes are deleted unless `--keep`; failing and errored probes are retained as evidence. The run root is deleted only when cleanup leaves it empty.

### Verifying a failure

A FAIL records that the actual trigger did not match `expect` in the probe; whether it warrants a change is a judgment. Verify the failure's implied defect before recommending a description or case change.

- **Check the artifacts and promise.** Read the prompt, transcript diagnostics, the skill's description/SPEC promise, and the competitor descriptions named by the case line's `available=` field. For under-triggering, confirm the description misses a situation the skill owns. For over-triggering, confirm the description claims that work.
- **Check the advertised competitors.** Every probe advertises the target plus the case's selected synthetic competitors, so there is always an alternative beside the target and single-skill fallback is not an explanation. For a negative over-trigger, inspect the available competitor descriptions: if no competitor plausibly owns the prompt, the case is defective; if a competitor plausibly owns it, the over-trigger is material evidence against the target description unless repeats show isolated variance. For a positive under-trigger, if a competitor claims the target's own task, the case is defective.
- **Judge materiality.** Apply the shared verdicts to the failure's implied defect: a negative over-trigger with no plausible alternative owner is a case defect; one with a plausible alternative owner is material unless repeats show variance. A positive under-trigger is a case defect when a competitor claims the target's task. Isolated model variance is immaterial unless it is consistent. With `--repeats`, a single mismatch among many matches is weak evidence unless it shows a consistent direction.
- **Generalize.** Judge against the skill's general promise and trigger boundary, not just the case prompt. Keep valid cases intact, change a case only when its prompt or expectation is defective, and write description wording that applies beyond one case prompt.

### Classifying a failure

Classify each material FAIL before reporting a recommended next step. Refuted and immaterial FAILs need no classification.

| Failure | Diagnosis | Recommended next step |
| --- | --- | --- |
| Under-trigger | The description misses a situation the skill covers. | Add or front-load the missing trigger words or situation, judged against the skill's promise rather than the case prompt alone. |
| Over-trigger | The description claims work the skill does not own. | Narrow the wording first; name a boundary only if narrowing cannot exclude the neighbour, and only where the description claims that work. |
| Case defect | The prompt is ambiguous, breaks the prompt rules in `authoring.md`, `expect` contradicts the skill's promise, or the advertised competitors make the case invalid (no plausible owner for a negative over-trigger, or a competitor claims the target's task in a positive under-trigger). | Correct the prompt, expectation, or competitor selection; the description follows the skill's promise. Keep valid cases as written. |

For a description change, include in the recommendation:

- The current and proposed text.
- The failing cases it targets and the risk to passing cases.
- A proposal that keeps the description within 1024 characters.
- Front-loaded words the invoking prompt is likely to use.
- Generalized trigger wording that applies beyond the case prompt, with no case IDs.
- One recommendation per failure.

For a case change, include in the recommendation:

- The current and proposed prompt or `expect`.
- Why the case does not match the skill's promise.

### Limits

- Probes receive the target runtime skill: `SKILL.md` and any existing `references/`, `scripts/`, `assets/`, and `agents/` directories. They also receive one generated sparse runtime skill for each competitor selected by that case, carrying only the declared name and description with a neutral generic body. `SPEC.md`, `tests/`, loose files, and unknown directories are not exposed.
- Competitors are authored synthetic alternatives. Probes advertise them and permit loading them, but do not grade competitor execution, body, or output, and do not model a real installed skill catalogue or measure selection among actual neighbouring skills.
- Tests description triggering only; it does not test execution, supporting files, tool use after loading, or output quality.
- User-invoked skills have no model-facing description or trigger cases, so they cannot be evaluated.
- There are no fixtures, multi-turn conversations, or repository setup.
- Evaluation applies the authored case file as-is: it does not enforce skill eligibility or case-file coverage. Run `validate` for those authoring checks.
- The probe denies all actions except loading the target skill and the competitors advertised for that case. Global OpenCode configuration, instructions, plugins, and globally installed skills can still influence a run.
