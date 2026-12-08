# Skill Authoring

A locally authored skill lives under `src/<name>/`: `SKILL.md` for the agent that runs the skill, `SPEC.md` for the agent that authors or changes it, and, for a model-invoked skill, `tests/description-trigger.json` for trigger testing.

Load `writing-for-agents` before this guide. It owns the writing craft — descriptions, frontmatter, body structure, leading words, progressive disclosure, and pruning. This guide owns the repository mechanics: where files live, what the SPEC records, how trigger cases are generated, and when the work is done.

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

## Invocation

A model-invoked skill keeps a description and ships trigger cases. A user-invoked skill sets `disable-model-invocation: true`, writes the description as a human-facing label, records the explicit request in `## Trigger`, and ships no `tests/` directory. For the invocation choice and frontmatter, follow `writing-for-agents` and its `SKILL-MECHANICS.md`.

## Workflow

0. Load `writing-for-agents`. Done when its guidance is in context.
1. Capture only what the three SPEC sections need. If the request or an approved issue already states them, skip the interview. Done when you can state Trigger, Job, and Non-goals in one sentence each.
2. Write or update `SPEC.md` from the template below. Done when all three sections are populated.
3. Confirm the SPEC with the user only when Trigger, Job, or Non-goals are ambiguous, or the change alters an existing contract. Done when the contract is approved or you have established that it is unambiguous.
4. Draft `SKILL.md` and any runtime resources. Write the description from `## Trigger`. Done when `SKILL.md` and its resources exist and follow `writing-for-agents`.
5. For a model-invoked skill, generate trigger cases from `SPEC.md` using the [authoring guide](description-trigger/authoring.md). Done when every Trigger branch and boundary has a case and the case file meets the three-positive/three-negative minimum. For a user-invoked skill, skip this step and step 6.
6. Run `description-trigger validate src/<name>`. Done when it exits 0.
7. Report the files changed, the validation result, and any deferred evaluation. Done when the report names all three. Leave `description-trigger evaluate` to an explicit request; see the [evaluation guide](description-trigger/evaluation.md).

## SPEC template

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

`## Trigger` lists distinct situations: positive branches that should invoke the skill and negative boundaries that should not. Every listed branch and boundary gets at least one case. The SPEC has no minimum number of positive or negative branches; the case file does.

`## Job` carries the output shape and the done criteria. `## Non-goals` names the adjacent work the skill must not claim.

## Tests

Trigger cases come from `SPEC.md`, not from the description. Every positive branch and negative boundary in `## Trigger` gets at least one case; the six prompt categories in the authoring guide cover situations the SPEC may not name. The case file needs at least three positive and three negative cases.

Validation is mandatory for every model-invoked skill: `description-trigger validate src/<name>` reads `src/<name>/tests/description-trigger.json` by default. Evaluation is a separate explicit-request workflow.

## Modify an existing skill

Read `SPEC.md` first. If the change leaves Trigger, Job, and Non-goals unchanged, leave the SPEC alone and make the smallest coherent change. If the change alters the contract, update the SPEC first, then the description, then the cases. Validate every modified model-invoked skill; leave evaluation to explicit request.

## Done

- [ ] A model-invoked skill has `SKILL.md` and `SPEC.md`; all three SPEC sections are populated; `SKILL.md` follows `writing-for-agents`; every SPEC branch and boundary has a case; the case file has at least three positive and three negative cases; `description-trigger validate src/<name>` exits 0.
- [ ] A user-invoked skill has `SKILL.md` and `SPEC.md`; `disable-model-invocation: true`; `## Trigger` describes the explicit request; no `tests/` directory.
- [ ] A modification changed the SPEC only when the contract changed, and the cases only when `## Trigger` changed.
- [ ] The report lists the files changed, the validation result, and any deferred evaluation.

## Guardrails

- Name the directory in lowercase kebab-case and match the frontmatter `name`. Keep the original name on modification; do not create a `-v2`.
- Optional runtime resources (`references/`, `scripts/`, `assets/`, `agents/`) may live beside the required files. Reach them only through `SKILL.md` pointers, following `writing-for-agents`.
- `tests/` holds test data only; put runtime resources elsewhere.
