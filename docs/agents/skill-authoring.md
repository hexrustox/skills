# Skill Authoring

A locally authored skill lives under `src/<name>/`. This guide owns the repository mechanics: layout, the SPEC contract, trigger cases, and the authoring workflow. Load `writing-for-agents`: that skill owns the writing craft — descriptions, frontmatter, body structure, leading words, progressive disclosure, and pruning.

**Out of scope:** skill output-quality testing, execution testing, auditing, and packaging.

## Layout

```text
src/
  <name>/
    SKILL.md
    SPEC.md
    tests/
      description-trigger.json   # model-invoked only
    references/                  # optional
    scripts/                     # optional
    assets/                      # optional
    agents/                      # optional
```

`SKILL.md` is the runtime instruction. `SPEC.md` is the authoring contract; it is never a runtime reference. `tests/` holds test data only.

Name the directory in lowercase kebab-case and match the frontmatter `name`. Keep the original name on modification (no `-v2`). Optional runtime resources (`references/`, `scripts/`, `assets/`, `agents/`) live beside the required files and are reached only through `SKILL.md` pointers.

## Invocation

A model-invoked skill ships a description and trigger cases. A user-invoked skill sets `disable-model-invocation: true`, writes a human-facing description, records the explicit request in `## Trigger`, and ships no `tests/` directory. For the invocation choice and frontmatter, follow `writing-for-agents`.

## Workflow

1. Capture only what the three SPEC sections need. If the request or an approved issue already states them, skip the interview. Done when you can state Trigger, Job, and Non-goals in one sentence each.
2. Write or update `SPEC.md` from the template below. Done when all three sections are populated.
3. Confirm the SPEC with the user only when Trigger, Job, or Non-goals are ambiguous, or the change alters an existing contract. Done when the contract is approved or you have established that it is unambiguous.
4. Draft `SKILL.md` and any runtime resources. Write the description from `## Trigger`. Done when `SKILL.md` and its resources exist and follow `writing-for-agents`.
5. For a model-invoked skill, launch a fresh-context subagent to generate trigger cases from `SPEC.md` with the [authoring guide](description-trigger/authoring.md). Give it the skill path and the guide, not `SKILL.md` or the description. Done when the subagent reports every branch and boundary in `## Trigger` has a case and `description-trigger validate src/<name>` exits 0. For a user-invoked skill, skip this step.
6. Report the files changed, the validation result, and any deferred evaluation. Done when the report names all three.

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

`## Trigger` lists distinct situations. For a model-invoked skill, list the positive branches that should invoke it and the negative boundaries that should not; a user-invoked skill writes the explicit request that invokes it, in place of the **Fire when** / **Do not fire when** pair. `## Job` carries the output shape and done criteria. `## Non-goals` names the adjacent work the skill must not claim.

## Modify an existing skill

Read `SPEC.md` first. If Trigger, Job, and Non-goals stay unchanged, leave the SPEC alone and make the smallest coherent change. If the contract changes, update the SPEC first, then the description. When `## Trigger` changed, launch a fresh-context subagent to update and validate the trigger cases with the [authoring guide](description-trigger/authoring.md).
