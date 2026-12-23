# Skill Authoring

A locally authored skill lives under `src/<name>/`. This guide owns the repository mechanics: layout, the SPEC contract, invocation eligibility, and the skill authoring workflow. Load skill `writing-for-agents`: that skill owns the writing craft — descriptions, frontmatter, body structure, leading words, progressive disclosure, and pruning. Case authoring and evaluation consume this contract and do not redefine skill layout, invocation eligibility, or SPEC meaning.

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

Name the directory in lowercase kebab-case and match the frontmatter `name`. The directory basename is the skill ID used by repository commands and test paths. Keep the original name on modification (no `-v2`). Optional runtime resources (`references/`, `scripts/`, `assets/`, `agents/`) live beside the required files and are reached only through `SKILL.md` pointers.

## Invocation

A model-invoked skill is eligible when it has a non-empty description and neither `disable-model-invocation: true` nor `metadata.opencode/autoinvoke: false` excludes it from model invocation. Keep the description within OpenCode's 1024-character limit. A user-invoked skill sets `disable-model-invocation: true`, writes a human-facing description, and records the explicit request in `## Trigger`. For the invocation choice and frontmatter, follow skill `writing-for-agents`.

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

`## Trigger` lists distinct situations. A model-invoked skill requires both **Fire when**, listing the situations that should invoke it, and **Do not fire when**, listing the situations that should not; these lists own invocation. A user-invoked skill writes the explicit request that invokes it, in place of the **Fire when** / **Do not fire when** pair. `## Job` states the observable outputs and done criteria. `## Non-goals` names the adjacent work the skill must not claim and constrains what the skill does once invoked. A non-goal prevents invocation only when the same boundary is stated under **Do not fire when**.

## Modify an existing skill

Read `SPEC.md` first. If Trigger, Job, and Non-goals stay unchanged, leave the SPEC alone and make the smallest coherent change. If the contract changes, update the SPEC first, then the description.

## Package skills

From the repository root, package one skill or every discovered skill:

```sh
package-skill <name>
package-skill --all
```

Provide exactly one of `<name>` or `--all`. `--all` discovers immediate child directories of `src/` that contain `SKILL.md` in sorted order and ignores other entries. An empty selection prints `Packaged 0 skills` on stdout and exits 0 without creating `skills/`.

The command writes a real `skills/<name>/` directory whose relative symlinks expose only the runtime skill from `src/<name>/`: `SKILL.md` and each existing optional runtime resource defined in § Layout. `SPEC.md`, `tests/`, loose files, and unknown directories are never packaged.

```text
skills/
  <name>/
    SKILL.md -> ../../src/<name>/SKILL.md
    references -> ../../src/<name>/references   # when present
```

Packaging checks only for `SKILL.md`, source and destination root availability, and path containment. It does not validate skill frontmatter, naming conventions, descriptions, or description-trigger and output-eval metadata.

Each package is staged in a sibling temporary directory and swapped into place, replacing an existing `skills/<name>/` directory or symlink wholesale without following the destination link. A staging failure leaves the previous package intact, and stale links disappear after a successful replacement. Under `--all`, each selected skill is packaged independently: a per-skill failure, including path containment, is reported on stderr without preventing later skills from being packaged, and any per-skill failure makes the command exit 1. The command creates `skills/` when it packages a skill, reports successful packages on stdout, writes failures as `error:` lines on stderr, and exits 0 on success, 1 for staging or replacement failures (including any per-skill failure under `--all`), and 2 for invocation, root, or path-containment errors before packaging starts.

Because the package links to source runtime entries, edits inside an already-linked runtime directory appear through the package immediately. Adding, removing, or renaming `SKILL.md` or a top-level runtime entry requires rerunning `package-skill`; otherwise the package is incomplete or contains a broken link. `skills/` is a committed distribution directory and is not hand-edited.

**Compatibility:** as of `vercel-labs/skills` v1.12.2, discovery ignores symlinked skill folders, so `skills/<name>/` must remain a real directory. Installing from a cloned repository on POSIX follows these in-repository links, but local-path installs reject links that leave the skill folder, and Windows checkouts of Git symlinks are unreliable.
