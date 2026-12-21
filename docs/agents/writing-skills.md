# Skill Authoring

A locally authored skill lives under `src/<name>/`. This guide owns the repository mechanics: layout, the SPEC contract, and the skill authoring workflow. Load skill `writing-for-agents`: that skill owns the writing craft — descriptions, frontmatter, body structure, leading words, progressive disclosure, and pruning.

**Out of scope:** description-trigger and output-eval case authoring and evaluation (separate explicit-request workflows), execution testing, auditing, and packaging.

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
```

`SKILL.md` is the runtime instruction. `SPEC.md` is the authoring contract; it is never a runtime reference.

Name the directory in lowercase kebab-case and match the frontmatter `name`. Keep the original name on modification (no `-v2`). Optional runtime resources (`references/`, `scripts/`, `assets/`, `agents/`) live beside the required files and are reached only through `SKILL.md` pointers.

## Invocation

A model-invoked skill ships a description. A user-invoked skill sets `disable-model-invocation: true`, writes a human-facing description, and records the explicit request in `## Trigger`. For the invocation choice and frontmatter, follow skill `writing-for-agents`.

## Workflow

1. Capture only what the three SPEC sections need. If the request or an approved issue already states them, skip the interview. Done when you can state Trigger, Job, and Non-goals in one sentence each.
2. Write or update `SPEC.md` from the template below. Done when all three sections are populated.
3. Confirm the SPEC with the user only when Trigger, Job, or Non-goals are ambiguous, or the change alters an existing contract. Done when the contract is approved or you have established that it is unambiguous.
4. Draft `SKILL.md` and any runtime resources. Write the description from `## Trigger`'s **Fire when** branches, positively scoped; **Do not fire when** and `## Non-goals` stay in the SPEC and are not copied into the description. Done when `SKILL.md` and its resources exist and follow skill `writing-for-agents`.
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

`## Trigger` lists distinct situations. For a model-invoked skill, list the situations that should invoke it and the situations that should not; a user-invoked skill writes the explicit request that invokes it, in place of the **Fire when** / **Do not fire when** pair. `## Job` carries the output shape and done criteria. `## Non-goals` names the adjacent work the skill must not claim. Invocation boundaries belong under **Do not fire when**; `## Non-goals` constrains what the skill does once invoked. If a non-goal should prevent invocation, move it to **Do not fire when**.

## Modify an existing skill

Read `SPEC.md` first. If Trigger, Job, and Non-goals stay unchanged, leave the SPEC alone and make the smallest coherent change. If the contract changes, update the SPEC first, then the description.
