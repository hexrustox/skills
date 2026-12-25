# Skill Authoring

A locally authored skill lives under `src/<name>/`. This guide owns the repository mechanics: layout, the SPEC contract, invocation eligibility, and the skill authoring workflow. Load skill `writing-for-agents`: that skill owns the writing craft. Case authoring and evaluation consume this contract and do not redefine skill layout, invocation eligibility, or SPEC meaning.

**Out of scope:** description-trigger and output-eval case authoring and evaluation (separate explicit-request workflows), execution testing, and auditing.

## Layout

```text
src/
  <name>/
    SKILL.md
    SPEC.md
    references/                  # optional
    scripts/                     # optional
    assets/                      # optional
    agents/                      # optional
    tests/                       # optional; case data, never runtime
```

`SKILL.md` is the runtime instruction. `SPEC.md` is the authoring contract; it is never a runtime reference. `tests/` holds test data for the skill testing workflows and is never part of the runtime skill.

Name the directory in lowercase kebab-case and match the frontmatter `name`. The directory basename is the skill ID used by repository commands and test paths. Keep the original name on modification. Optional runtime resources (`references/`, `scripts/`, `assets/`, `agents/`) live beside the required files and are reached only through `SKILL.md` pointers.

Invoke another skill with `Load skill` plus the skill name in backticks at the point its instructions are needed, for example Load skill `grilling`. Naming a skill is otherwise allowed only to cite a standard this skill enforces, such as the `writing-tests` standard. Name adjacent work in `## Non-goals` or plain language instead of recommending or redirecting to another skill. This applies to both `SKILL.md` and `SPEC.md`.

## Invocation

A model-invoked skill is eligible when it has a non-empty description and neither `disable-model-invocation: true` nor `metadata.opencode/autoinvoke: false` excludes it from model invocation. Keep the description within OpenCode's 1024-character limit. A user-invoked skill sets `disable-model-invocation: true`, writes a human-facing description, and records the explicit request in `## Trigger`. For the invocation choice and frontmatter, load skill `writing-for-agents`.

## Workflow

1. Capture only what the three sections of the SPEC template below need. If the request or an approved issue already states them, skip the interview. Done when you can state Trigger, Job, and Non-goals in one sentence each.
2. Write or update `SPEC.md` from the template below. Done when all three sections are populated.
3. Confirm the SPEC with the user only when Trigger, Job, or Non-goals are ambiguous, or the change alters an existing contract. Done when the contract is approved or you have established that it is unambiguous.
4. Draft `SKILL.md` and any runtime resources. Write the description from `## Trigger`'s **Fire when** branches, positively scoped; the other SPEC sections stay in the SPEC. Load skill `writing-for-agents` for the writing craft. Done when `SKILL.md` and its resources exist and follow it.
5. Report the files changed and any deferred follow-up. Done when the report names both.

## SPEC

```markdown
# <skill-name>

## Trigger

**Fire when:**
- <situation>

**Do not fire when:**
- <situation>

## Job

<What the skill enables, what it produces, and what done looks like.>

## Non-goals

- <What it deliberately does not cover.>
```

`## Trigger` lists distinct situations. A model-invoked skill requires both **Fire when**, listing the situations that should invoke it, and **Do not fire when**, listing the situations that should not; these lists own invocation. A user-invoked skill writes the explicit request that invokes it, in place of the **Fire when** / **Do not fire when** pair. `## Job` states the observable outputs and done criteria. `## Non-goals` names the adjacent work the skill must not claim and constrains what the skill does once invoked. A non-goal prevents invocation only when the same boundary is stated under **Do not fire when**.

## Modify an existing skill

Read `SPEC.md` first. If Trigger, Job, and Non-goals stay unchanged, leave the SPEC alone and make the smallest coherent change. If the contract changes, update the SPEC first, then the description.
