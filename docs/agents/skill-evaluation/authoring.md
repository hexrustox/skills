# Skill Evaluation Case Authoring

Write and validate output-evaluation cases for one skill at a time, from its SPEC only.

Run `skill-evaluation validate` from the editable install described in `tools/skill-evaluation/AGENTS.md`.

## Input

Read only `src/<skill-id>/SPEC.md`. Do not read `SKILL.md`, any `references/` or other runtime resource, any existing case under `tests/`, or the skill's implementation. The cases must measure the contract, not the current implementation.

If `SPEC.md` is missing, or `## Trigger`, `## Job`, and `## Non-goals` cannot support at least one observable claim, report the gap and stop. Do not invent requirements, edit the SPEC, or fall back to the skill.

Validation also requires `SKILL.md`. If it is missing, report the gap and stop; creating it is a separate skill-authoring task.

## Layout

Cases live under the skill's `tests/` directory, one directory per case:

```text
src/<skill-id>/tests/<case-id>/
  eval.json
  assertion.json
  files/            # optional fixtures
```

`<case-id>` is the directory basename and must be lowercase kebab-case. Every directory under `tests/` is treated as a case, so a malformed case cannot be skipped. Loose files in `tests/` are ignored, so `description-trigger.json` can coexist.

## `eval.json`

`eval.json` has exactly `prompt` and `files`:

```json
{
  "prompt": "Summarize the invoice in input/invoice.txt and write the result to summary.md.",
  "files": {
    "invoice.txt": "input/invoice.txt",
    "notes.md": "input/notes.md"
  }
}
```

- `prompt` is a literal, single-turn, self-contained request. It names the fixture destinations the target should use; it has no templating, no conversation history, and no follow-up turns.
- `files` maps each source under `files/` to a destination in the target's workspace. Only mapped sources are copied; unlisted files under `files/` are ignored. An empty map is allowed.
- Source and destination paths are canonical and relative: no absolute paths, no `.`, no `..`, and no empty path segments.
- A source must exist under `files/`, be a regular file, and not be a symlink; parent directories on the mapped source path must not be symlinks either.
- Destinations must stay inside the workspace. Root `opencode.json`, `opencode.jsonc`, `.opencode/**`, `AGENTS.md`, and `CLAUDE.md` are reserved and rejected.
- Two destinations must not be equal or prefix-collide (`notes` and `notes/summary.md` collide).

## `assertion.json`

`assertion.json` is an object keyed by assertion name:

```json
{
  "summary-states-total": "summary.md states the invoice total.",
  "summary-names-vendor": "summary.md names the vendor."
}
```

- Assertion names are lowercase kebab-case.
- Each value is one atomic, non-empty, observable claim about the produced result, such as a file's content. Do not combine claims and do not assert on the process, reasoning, or transcript.
- Every case needs at least one assertion. All assertions must be true for a case to pass.

## Workflow

1. **Scope the SPEC.** Done when you can state the skill's trigger situations, its job and output shape, and its non-goals.
2. **Design the cases.** Cover the trigger situations, the job's observable outputs, and the non-goals. Use synthetic fixtures only: deterministic, minimal, and free of sensitive data. Done when every claim you intend to grade comes from the SPEC and every case has a literal prompt, its fixture map, and its assertions.
3. **Write the cases and fixtures.** Create only the directories and files described above. Done when every case directory contains exactly `eval.json`, `assertion.json`, and optional `files/`.
4. **Validate and stop.** From the repository root, run `skill-evaluation validate src/<skill-id>`. Fix every reported field or path and rerun on exit 2. Done when validation exits 0 and prints the summary.
5. **Report.** Name the files created, the cases and assertion counts, the validation summary, and any SPEC gap you had to stop on. Done when the report is delivered.

## Limits

- Cases are single-turn and self-contained, with synthetic fixtures only.
- Validation checks structure, paths, and the fixture map; it does not judge whether an assertion is correct, observable, or achievable.
- The evaluation target is file-only in v1. Do not author cases that need shell commands, web access, subagents, MCP, questions, or image generation; they cannot be evaluated.
- Coverage is exactly one skill's authored suite. There is no repository-wide evaluation mode.

## No evaluation or skill edits

Authoring stops at validation. Do not run `skill-evaluation evaluate`, inspect target output, or grade anything; evaluation is a separate workflow in a separate session, covered by `docs/agents/skill-evaluation/evaluation.md`.

Do not edit `SKILL.md`, `SPEC.md`, references, or any other skill file. If the SPEC is insufficient, report the gap rather than changing the skill. Changing the skill or its SPEC is a separate task.
