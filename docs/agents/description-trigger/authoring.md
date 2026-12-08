# Description-Trigger Case Authoring

Writing and validating `description-trigger` cases for a model-invoked skill.

## Case file

One JSON file per model-invoked skill at `src/<skill-id>/tests/description-trigger.json`; `<skill-id>` is the skill directory basename, not the frontmatter `name`. The skill's `tests/` directory is reserved for test data; create it when writing its first case file.

The case-authoring workflow also requires `SPEC.md`; if it is missing, stop and create it through `docs/agents/skill-authoring.md`.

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
- At least three cases have `expect: true` and at least three have `expect: false`.
- Unknown fields, missing fields, duplicate JSON keys, and wrong types are rejected.
- The skill directory must exist, use a kebab-case name, contain `SKILL.md`, have a non-empty description, and remain visible to model invocation. `disable-model-invocation: true` and `metadata.opencode/autoinvoke: false` are rejected.

## Authoring workflow

Author cases for one model-invoked skill at a time.

1. **Scope the SPEC.** Read only `src/<skill-id>/SPEC.md`; do not read `SKILL.md` or other skills. Done when you can state every positive branch and negative boundary in `## Trigger` and the non-goals.
2. **Generate the cases.** Create `src/<skill-id>/tests/description-trigger.json` with at least three positive and three negative cases. Every positive branch and negative boundary in `## Trigger` gets at least one case; the categories below cover situations the SPEC may not name. Done when every SPEC branch and boundary has a case and the counts pass.
3. **Validate and stop.** Run `description-trigger validate src/<skill-id>`. A pass prints the skill, case file, and positive/negative counts and exits 0. Fix the reported problem and rerun on exit 2. Done when validation exits 0.

`SPEC.md` has no minimum number of positive or negative branches; the three-positive/three-negative minimum applies to the case file.

### Prompt categories

| `expect` | Category | The prompt should... |
| --- | --- | --- |
| `true` | Direct request | name the task or artifact the skill handles. |
| `true` | Indirect request | describe the goal or symptom without naming the task directly. |
| `true` | Near-miss phrasing | resemble a neighbour's task but still match this skill's promise. |
| `false` | Adjacent task | belong to a neighbouring skill, not this one. |
| `false` | Out-of-scope task sharing keywords | use this skill's vocabulary for a different job. |
| `false` | Too-vague request | carry too little signal for any skill to claim it. |

### Prompt rules

- Write a single-turn request a user could send as-is; include the context and data the prompt needs.
- Keep every prompt self-contained: no fixture files, repository paths, conversation history, or follow-up turns.
- Test description triggering, not explicit invocation: do not write "use the <skill> skill", "load <skill>", or name the skill as a command.
- Test one decision per prompt.

### No skill edits

Do not edit `SPEC.md`, `SKILL.md`, or other skill files while authoring cases. If `SPEC.md` is missing, `## Trigger` is ambiguous, or a branch is missing, record the gap and stop; changing the skill is a separate task from authoring its cases.
