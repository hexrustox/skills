# Description-Trigger Evaluation

Run isolated probes against a case file to test whether a skill's description triggers at the right moments.

## Before you start

Evaluate one skill at a time, in a session that has not authored or edited that skill's cases or description — not even through a fresh-context subagent. Run each evaluation once: apply approved optimizations after it, then stop.

## Workflow

1. **Inherit the session's model unless the user names one.** Pass `provider/model` or `provider/model#variant` to `--model`. If you cannot name the string, read `info.model` from `opencode session export "$OPENCODE_SESSION_ID"`. Done when you can name the model string you will pass.
2. **Run the probes.** From the repository root:

   ```sh
   description-trigger evaluate src/<skill-id> --model <provider/model[#variant]>
   ```

   Add `--repeats N` for a stability read, `--parallel` to run every case and repeat at once, or `--keep` to inspect passing probes; `--jobs N` bounds concurrency and cannot be combined with `--parallel`. `description-trigger evaluate --help` is the source for every option and default. Done when every probe has finished and the report is printed.
3. **Read every result.** Read each PASS, FAIL, and ERROR with the rules below. Done when every case has a state and every FAIL or ERROR has its actual value and diagnostic.
4. **Optimize each FAIL.** Skip this step when every case passed. If any result is ERROR, stop and report the errors; the actual trigger is unknown, so a new evaluation is needed. For each FAIL, classify it and draft one targeted change with the rules below. Present the current text, proposed text, failing case IDs, and risk to passing cases; ask the user to approve or reject each proposal. Done when every FAIL has a classification, every proposal shows current and proposed text, and the user has decided every proposal.
5. **Apply approved changes and report.** Apply only accepted proposals with the smallest edit. If a case file changed, run `description-trigger validate src/<skill-id>` and fix validation errors. If you changed the description or cases, a new evaluation session verifies the whole case file. Report the probe run summary, each failure's classification and decision, the files changed, and the follow-up evaluation needed. Done when approved edits are applied or deferred, the report is delivered, and no probe ran after an edit.

## Reading a result

A mismatch is under-triggering when `expected=true actual=false` and over-triggering when `expected=false actual=true`. ERROR means the actual trigger is unknown, not `false`.

| Actual | Meaning |
| --- | --- |
| `true` | A target-skill call reaches completed status, even if OpenCode later times out or exits non-zero; the report adds a note. |
| `false` | The run finishes cleanly with no target-skill call. |
| `ERROR` | Unknown: a target call errors or stays incomplete, a run-level error occurs, a malformed transcript has no decisive target event, or a timeout or non-zero exit happens before a target call completes. |

Errors are decisive: a run-level error or a target-call error is ERROR even if another target call completed. Calls to other skills are diagnostics and never decide the result.

With `--repeats`, actual values appear in run order and `matched=N/M` counts matches. A case is PASS only when every repeat matches; FAIL when every repeat is decisive but at least one mismatches; ERROR when any repeat is undecided.

## Optimizing a failure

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

## Report and exit codes

Each case line shows state, case ID, expected trigger, actual trigger (`ERROR` when undecided), optional `matched=N/M`, and duration, with any note, error, or diagnostic. The summary prints the shared probe directory once: probes live under `/tmp/skill-description-trigger/run-<random>/<case-id>`, and repeats after the first add `-2`, `-3`, and so on. Passing probe directories are deleted unless `--keep`; failing and errored cases keep every repeat's directory, and a run directory with no probes left is removed. The summary also records passed, failed, and error counts, cases, runs, duration, skill, case file, model, and OpenCode version.

| Exit | Meaning |
| --- | --- |
| 0 | Every case passed. |
| 1 | At least one case failed and none errored. |
| 2 | At least one case errored, or the invocation, skill directory, or case file is unusable. |

## Limits

- Tests description triggering only; it does not test execution, supporting files, tool use after loading, or output quality.
- Tests one skill per invocation in isolation; it cannot measure competition or selection among neighbouring skills.
- User-invoked skills have no model-facing description or trigger cases, so they cannot be evaluated.
- Results are model-specific: a pass or fail applies to the `--model` you passed, not to every model.
- Prompts are single-turn and self-contained; there are no fixtures, multi-turn conversations, or repository setup.
- Coverage is exactly the authored case file; skills without one are not audited.
- Evaluation applies the authored case file as-is: it does not enforce skill eligibility or the three-positive/three-negative coverage minimum. Run `validate` for those authoring checks.
- The probe denies all actions except loading the target skill, but global OpenCode configuration, instructions, and plugins can still influence a run.
