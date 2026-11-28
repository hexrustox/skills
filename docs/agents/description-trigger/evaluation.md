# Description-Trigger Evaluation

Running `description-trigger` probes against a validated case file for a skill.

## Evaluation workflow

Evaluate one skill at a time in a session that has not authored or edited its cases or description before the run, not even through a fresh-context subagent. After the run, the session may apply user-approved optimizations, but it must not re-run probes after an edit.

1. **Inherit the session's model, unless the user specifies one.** Use the model the evaluation session is running. If the user asks for a particular model, use that instead. Pass `provider/model` or `provider/model#variant`; `--model` is required and the report records it. If the exact string is not in your context, read `info.model` from `opencode session export "$OPENCODE_SESSION_ID"`. Done when you can name the model string you will pass.
2. **Run the probes.** From the repository root:

   ```sh
   description-trigger evaluate skills/<skill-id> --model <provider/model[#variant]>
   ```

   Options: `--repeats N` (default 1), `--jobs N` (parallel probes, default 1), `--timeout SECONDS` (default 300), `--keep` (keep passing probe directories), `--keep-dir PATH` (directory for retained probe output, default `.description-trigger` in the current directory), `--standalone` (avoid a shared background OpenCode service), and `--cases PATH` (default derived case path). Done when every probe has finished and the report is printed.
3. **Interpret the results.** Read every PASS, FAIL, and ERROR with the rules below. Done when every case has a state and every FAIL or ERROR has its actual value and diagnostic.
4. **Optimize failed cases.** Skip this step when every case passed. Do not optimize a run that contains an ERROR; report the errors and schedule a new evaluation. For each FAIL, classify it and draft one targeted change using the rules below. Present each proposal with the current text, the proposed text, the failing case IDs, and the risk to passing cases; ask the user to approve or reject it. Done when every FAIL has a classification, every proposed change shows current and proposed text, and the user has decided every proposal.
5. **Apply approved changes and report.** Apply only accepted proposals, using the smallest edit that addresses the failure. If a case file changed, run `description-trigger validate skills/<skill-id>` and fix validation errors. Do not re-run the probes in this session; the edit is unverified until a new evaluation session runs the whole case file. Report the probe run summary, each failure's classification and decision, the files changed, and the follow-up evaluation needed. Done when approved edits are applied or explicitly deferred, the report is delivered, and no probe was re-run after an edit.

### Reading a case result

A mismatch is under-triggering when `expected=true actual=false` and over-triggering when `expected=false actual=true`. ERROR means the actual trigger is unknown, not `false`.

An actual trigger is `true` when a target-skill call reaches completed status, even if OpenCode later times out or exits non-zero; the report adds a note. It is `false` only when the run finishes cleanly with no target-skill call. A target call that errors, a run-level error, a malformed transcript with no decisive target event, or a timeout or non-zero exit before a target call completes is ERROR. Calls to other skills are diagnostics and never decide the result.

With `--repeats`, actual values are listed in run order and `matched=N/M` shows how many matched.

### Optimizing a failed case

An ERROR means the actual trigger is unknown, so it is re-run rather than optimized.

Classify the failure before proposing a change:

| Failure | Meaning | Proposed change |
| --- | --- | --- |
| Under-trigger | `expected=true actual=false`; the description misses a situation the skill covers. | Add or front-load the missing trigger words or situation. |
| Over-trigger | `expected=false actual=true`; the description claims work the skill does not own. | Narrow the wording, name the boundary, or add an exclusion. |
| Case defect | The prompt is ambiguous, breaks the prompt rules, or `expect` contradicts the skill's promise. | Correct the prompt or expectation; do not bend the description to a bad case. |

For a description proposal, quote the current and proposed text, name the failing cases it targets, and state the over-trigger or under-trigger risk. Keep the description within 1024 characters, front-load words the invoking prompt is likely to use, and do not copy a case prompt verbatim or put case IDs in the description. For a case proposal, show the current and proposed prompt or `expect` and why the case does not match the skill's promise. Propose one change per failure; do not bundle unrelated edits. This is the only optimization round: after applying accepted changes, stop optimizing and report.

### Report fields and exit codes

Each case line shows state, case ID, expected trigger, actual trigger (`ERROR` when undecided), optional `matched=N/M`, and duration. Each kept probe's directory, transcript, and stderr are printed with any note, error, or diagnostic. Passing cases' probe directories are deleted unless `--keep`; failing and errored cases keep every repeat's directory. Kept directories are moved to `.description-trigger/run-*` in the current directory (or under `--keep-dir PATH`). The summary prints passed, failed, and error counts; cases; runs; total duration; skill; case file; model; OpenCode version; and the kept probe root when one exists.

| Exit | Meaning |
| --- | --- |
| 0 | Every case passed. |
| 1 | At least one case failed and none errored. |
| 2 | At least one case errored, or the invocation, skill, or case file is invalid. |

## Limits

- Tests description triggering only. It does not test skill execution, supporting files, tool use after loading, or output quality.
- Tests one skill in isolation. Only the target skill is installed, so it cannot measure competition or selection among neighbouring skills.
- Results are model-specific. A pass or fail applies to the model passed with `--model` (the session's model unless the user specified one), not to every model.
- Prompts are single-turn and self-contained; there are no fixture files, multi-turn conversations, or repository setup.
- One skill per invocation. There is no repository-wide or `--all` mode.
- The probe denies all actions except loading the target skill, but global OpenCode configuration, instructions, and plugins can still influence a run.
- Timeouts terminate the probe (SIGTERM, then SIGKILL after a short grace). Process termination targets Linux, the repository's environment. There is no step cap.
- The tool reports results; it does not recommend or apply description or case changes. The optimization step is agent judgment after the run.
- Coverage is per authored case file. Skills without a case file are not audited, and renamed skills are not detected.
