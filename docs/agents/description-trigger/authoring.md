# Description-Trigger Case Authoring

Write and validate `description-trigger` cases for one model-invoked skill at a time.

## Input

Read only `src/<skill-id>/SPEC.md`; do not read the skill's `SKILL.md` or description, or any other skill. `## Trigger` lists positive branches under **Fire when** and negative boundaries under **Do not fire when**; `## Non-goals` names adjacent work the skill must not claim. If the SPEC is missing, or `## Trigger` or `## Non-goals` is incomplete, report the gap and stop.

## Case file

A skill's cases live at `src/<skill-id>/tests/description-trigger.json`; `<skill-id>` is the directory basename, not the frontmatter `name`. `tests/` holds test data only; create it with the first case file.

The file is an object keyed by case ID. Each case has exactly `prompt` and `expect`:

```json
{
  "direct-invoice-text": {
    "prompt": "Pull the text out of the scanned invoice in this folder.",
    "expect": true
  },
  "summarize-pdf-argument": {
    "prompt": "Summarize the argument in this PDF.",
    "expect": false
  }
}
```

- Case IDs are lowercase kebab-case.
- `prompt` is a non-empty string; `expect` is a JSON boolean.
- At least three cases have `expect: true` and at least three have `expect: false`. The SPEC has no minimum number of branches; the three-positive/three-negative minimum is for the case file.
- Unknown fields, missing fields, duplicate JSON keys, and wrong types are rejected.
- The skill directory must exist, use a kebab-case name, contain `SKILL.md`, have a non-empty description, and remain visible to model invocation. `disable-model-invocation: true` and `metadata.opencode/autoinvoke: false` are rejected.

## Workflow

1. **Scope the SPEC.** Done when you can state every positive branch and negative boundary in `## Trigger` and the non-goals.
2. **Generate the cases.** Create the case file, drawing on the prompt categories below. Done when every positive branch and negative boundary in `## Trigger` has at least one case.
3. **Validate and stop.** Run `description-trigger validate src/<skill-id>`. Fix the reported problem and rerun on exit 2. Done when validation exits 0. Do not run `description-trigger evaluate`; evaluation is a separate workflow.

### Prompt categories

Use these six categories to cover situations the SPEC may not name.

| `expect` | Category | The prompt should... |
| --- | --- | --- |
| `true` | Direct request | name the task or artifact the skill handles. |
| `true` | Indirect request | describe the goal or symptom without naming the task directly. |
| `true` | Near-miss phrasing | resemble a neighbour's task but still match this skill's promise. |
| `false` | Adjacent task | belong to a neighbouring skill, not this one. |
| `false` | Out-of-scope task sharing keywords | use this skill's vocabulary for a different job. |
| `false` | Too-vague request | carry too little signal for any skill to claim it. |

### Prompt rules

- Write a single-turn, self-contained request a user could send as-is; include the context and data it needs, with no fixture files, repository paths, conversation history, or follow-up turns.
- Test description triggering, not explicit invocation: write a prompt that names the task or goal without naming or loading the skill.
- Test one decision per prompt.

### No skill edits

Do not edit `SPEC.md`, `SKILL.md`, or other skill files. Changing the skill, including its SPEC, is a separate task.
