## Skills library

- Locally authored skills live under `src/<name>/`: `SKILL.md`, `SPEC.md`, and, for model-invoked skills, `tests/description-trigger.json`.
- The previous user-facing skills are archived under `skills-deprecated/`; do not edit or add skills there.
- Vendored third-party skills live under `.agents/skills/` and are pinned in `skills-lock.json`; do not edit them.
- Before creating or modifying a skill, load `writing-for-agents` and read `docs/agents/skill-authoring.md`.
- When a skill writes a doc for agents to read, the preferred location is `docs/agents/<topic>.md` in the repo where the skill is invoked.

## Explicit-request workflows

Run the workflows below only when the user explicitly asks for them. Routine skill edits stay focused on the requested change.

### Evaluate skill description

Use `docs/agents/description-trigger/evaluation.md` to evaluate a skill's description.

## Agent skills

### Issue tracker

Issues and specs live in this repo's GitHub Issues, driven by the `gh` CLI. See `docs/agents/issue-tracker.md`.

### Triage labels

Five canonical roles, using the default label strings. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: one `GLOSSARY.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.
