# Description-Trigger Evaluation

Running `description-trigger` probes against a validated case file for a skill.

## Evaluation workflow

Evaluate one skill at a time, in a session that did not author or edit its cases or description. Do not edit them during evaluation.

1. **Inherit the session's model, unless the user specifies one.** Use the model the evaluation session is running. If the user asks for a particular model, use that instead. Pass `provider/model` or `provider/model#variant`; `--model` is required and the report records it. If the exact string is not in your context, read `info.model` from `opencode session export "$OPENCODE_SESSION_ID"`. Done when you can name the model string you will pass.
2. **Run the probes.** From the repository root:

   ```sh
   description-trigger evaluate skills/<skill-id> --model <provider/model[#variant]>
   ```

   Options: `--repeats N` (default 1), `--jobs N` (parallel probes, default 1), `--timeout SECONDS` (default 300), `--keep` (keep passing probe directories), `--keep-dir PATH` (directory for retained probe output, default `.description-trigger` in the current directory), `--standalone` (avoid a shared background OpenCode service), and `--cases PATH` (default derived case path). Done when every probe has finished and the report is printed.
3. **Interpret the results.** Read every PASS, FAIL, and ERROR with the rules below. Done when every case has a state and every FAIL or ERROR has its actual value and diagnostic.
4. **Report and stop.** Report the run summary and any kept probe paths. If the description needs a change, record it as a separate task. Done when the report is delivered and the session has made no case or description edits.

### Reading a case result

A mismatch is under-triggering when `expected=true actual=false` and over-triggering when `expected=false actual=true`. ERROR means the actual trigger is unknown, not `false`.

An actual trigger is `true` when a target-skill call reaches completed status, even if OpenCode later times out or exits non-zero; the report adds a note. It is `false` only when the run finishes cleanly with no target-skill call. A target call that errors, a run-level error, a malformed transcript with no decisive target event, or a timeout or non-zero exit before a target call completes is ERROR. Calls to other skills are diagnostics and never decide the result.

With `--repeats`, actual values are listed in run order and `matched=N/M` shows how many matched.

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
- The tool reports results; it does not recommend or apply description changes.
- Coverage is per authored case file. Skills without a case file are not audited, and renamed skills are not detected.
