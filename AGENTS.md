## Skills library

- The previous user-facing skills are archived under `skills-deprecated/`; do not edit or add skills there.
- Vendored third-party skills live under `.agents/skills/` and are pinned in `skills-lock.json`; do not edit them.
- When a skill writes a doc for agents to read, the preferred location is `docs/agents/<topic>.md` in the repo where the skill is invoked.

## Explicit-request workflows

Run the workflows below only when the user explicitly asks for them. Routine skill edits stay focused on the requested change.

### Evaluate skill description

Use `docs/agents/description-trigger/authoring.md` to author and validate cases. Use `docs/agents/description-trigger/evaluation.md` to evaluate them.

## Agent skills

### Issue tracker

Issues and specs live in this repo's GitHub Issues, driven by the `gh` CLI. See `docs/agents/issue-tracker.md`.

### Triage labels

Five canonical roles, using the default label strings. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: one `GLOSSARY.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.
