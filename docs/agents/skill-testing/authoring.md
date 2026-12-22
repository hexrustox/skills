# Skill Testing Case Authoring

Write and validate cases. The explicit request names the subject: output-eval cases or description-trigger cases. Read that subject's section; the shared contract applies to both.

## Shared contract

- Read only `src/<skill-id>/SPEC.md`. Do not read `SKILL.md`, the skill's description, any runtime resource, any existing case under `tests/`, the skill's implementation, or another skill's files. The cases must measure the contract, not the current implementation.
- If `SPEC.md` is missing, or the SPEC sections the subject requires cannot support a case, report the gap and stop. Validation also requires `SKILL.md`; if it is missing, report the gap and stop and leave creating it to skill authoring. Do not invent requirements or fall back to the skill. The subject section lists any further eligibility checks.
- Work one skill at a time. Cases live under `src/<skill-id>/tests/`; `<skill-id>` is the skill directory basename, not the frontmatter `name`.
- Case IDs are lowercase kebab-case. `tests/` holds test data only: output-eval cases are directories, and description-trigger cases share one `description-trigger.json` file. Every directory under `tests/` is an output-eval case, so a malformed case cannot be skipped; loose files there are ignored by output-eval validation, so the trigger file can coexist.
- Prompts are literal, single-turn, self-contained requests a user could send as-is: no templating, no conversation history or follow-up turns, and one case per prompt. Include the context and data the target needs.
- Authoring stops at validation. From the repository root, run the subject's `validate` command and fix every reported field or path, rerunning after exit 2. Do not run its `evaluate` command, inspect target output, or grade anything; evaluation is a separate workflow.
- Do not edit the skill: `SKILL.md`, `SPEC.md`, references, or any other skill file. A SPEC gap is reported, never patched; changing the skill or its SPEC is a separate task.
- Report the files created, the case counts (and assertion counts for output-eval), the validation summary, and any gap you had to stop on. Done when the report is delivered.

## Output-eval cases

An output-eval case tests the job: the observable outputs the skill produces for a request it owns. Trigger situations belong to description-trigger cases; this seam is single-turn and tests the job for a request the skill owns.

### Workflow

1. **Scope the SPEC.** Done when you can state the skill's job and output shape.
2. **Design the cases.** Cover every observable output in the job. Use synthetic fixtures only: deterministic, minimal, and free of sensitive data. Done when every graded claim traces to the SPEC, every observable output has coverage, and every case has its fixture map and assertions.
3. **Write the cases and fixtures.** Create only the directories and files described below. Done when every case directory contains exactly `eval.json`, `assertion.json`, and optional `files/`.
4. **Validate.** Run `output-eval validate src/<skill-id>`. Done when validation exits 0 and prints the summary.

### Layout

```text
src/<skill-id>/tests/<case-id>/
  eval.json
  assertion.json
  files/            # optional fixtures
```

`<case-id>` is the directory basename.

### `eval.json`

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

- `prompt` is the request; the prompt rules below apply.
- `files` maps each source under `files/` to a destination in the target role's workspace. Only mapped sources are copied; unlisted files under `files/` are ignored. An empty map is allowed.
- Source and destination paths are canonical and relative: no absolute paths, no `.`, no `..`, and no empty path segments.
- A source must exist under `files/`, be a regular file, and not be a symlink; parent directories on the mapped source path must not be symlinks either.
- Destinations must stay inside the workspace. Root `opencode.json`, `opencode.jsonc`, `.opencode/**`, `AGENTS.md`, and `CLAUDE.md` are reserved and rejected.
- Two destinations must not be equal or prefix-collide (`notes` and `notes/summary.md` collide).

### `assertion.json`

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

### Prompt rules

- The prompt names the fixture destinations the target should use, matching the `files` map.
- Keep the prompt **request-only**: state the task, its input context, and the fixture destinations. Requirements live in `SPEC.md` and graded claims in `assertion.json`, so the request stands on its own without either.

### Limits

- Validation checks structure, paths, and the fixture map; it does not judge whether an assertion is correct, observable, or achievable.
- For cases that need tools, read `evaluation.md` § Output-eval § Limits before designing them.

## Description-trigger cases

Write and validate cases for one model-invoked skill. `## Trigger` owns invocation: positive branches under **Fire when** and negative boundaries under **Do not fire when**. `## Non-goals` constrains execution once the skill is loaded; it is not a second source of negative trigger cases. Both sections are required in the SPEC.

### Workflow

1. **Scope the SPEC.** Done when you can state every positive branch and negative boundary in `## Trigger`.
2. **Design the cases.** Cover every positive branch and negative boundary in `## Trigger` and the prompt categories below. Coverage is the ceiling: each case must cover an uncovered item, and one case may cover several items, so merge overlaps and stop once everything is covered; do not add paraphrases. Use synthetic prompts only: deterministic, minimal, and free of sensitive data. Done when every prompt and expectation comes from the SPEC, every positive branch, negative boundary, and prompt category has a case, the case file meets the three-positive/three-negative minimum, every case has competitor availability, and no case duplicates another's coverage.
3. **Write the case file.** Create only `src/<skill-id>/tests/description-trigger.json`. Done when every case satisfies the `### Case file` constraints.
4. **Validate.** Run `description-trigger validate src/<skill-id>`. Done when validation exits 0 and prints the summary.

### Case file

A skill's cases live at `src/<skill-id>/tests/description-trigger.json`.

The file is an object with exactly `competitors` and `cases`. `competitors` is a shared catalogue mapping synthetic competitor skill names to non-empty descriptions. `cases` is an object keyed by case ID, and each case has exactly `prompt`, `expect`, and `available`:

```json
{
  "competitors": {
    "translate-document": "Translate a document into another language."
  },
  "cases": {
    "direct-summary": {
      "prompt": "Summarize this document for me.",
      "expect": true,
      "available": ["translate-document"]
    },
    "translate-near-miss": {
      "prompt": "Translate this document into French.",
      "expect": false,
      "available": ["translate-document"]
    }
  }
}
```

- Competitor names are lowercase kebab-case and must not equal the target skill directory name.
- `prompt` is a non-empty string; `expect` is a JSON boolean.
- `available` is a non-empty array of distinct competitor names from the catalogue. Every catalogue competitor must be selected by at least one case.
- The target skill is advertised implicitly and is never listed in `competitors` or `available`.
- Every case needs a competitor. Positives use a non-owning competitor, adjacent or out-of-scope negatives use a plausible owner, and too-vague negatives use any non-owning alternative.
- Competitor descriptions are invented from `SPEC.md`. Only the declared name and description are advertised, with a neutral generated body; competitor execution is not graded.
- At least three cases have `expect: true` and at least three have `expect: false`. The SPEC has no minimum number of branches; the three-positive/three-negative minimum is for the case file.
- A non-goal does not generate a trigger case unless the same boundary is stated under **Do not fire when**; invocation boundaries belong there.
- Unknown fields, missing fields, duplicate JSON keys, wrong types, invalid competitor names, unused competitors, and incoherent availability are rejected.
- The skill directory must exist, use a kebab-case name, contain `SKILL.md`, have a non-empty description, and remain visible to model invocation. `disable-model-invocation: true` and `metadata.opencode/autoinvoke: false` are rejected.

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

- Write prompts with no fixture files or repository paths.
- Test description triggering, not explicit invocation: name the task or goal without naming or loading the skill.

### Limits

- Validation checks catalogue coherence and selection references, not whether a competitor plausibly owns a prompt.
- Probes advertise authored synthetic competitors and do not grade their execution or model a real installed skill catalogue; competitor relevance remains a human judgment during evaluation.
