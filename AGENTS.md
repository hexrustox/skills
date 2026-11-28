## Skill authoring

- User-facing skills live under `skills/<name>/`.
- Vendored third-party skills live under `.agents/skills/` and are pinned in `skills-lock.json`; do not edit them.
- Before creating, editing, or reviewing a skill, read `docs/agents/skill-authoring.md`.
- When a skill writes a doc for agents to read, the preferred location is `docs/agents/<topic>.md` in the repo where the skill is invoked.

## Explicit-request workflows

Run the workflows below only when the user explicitly asks for them. Routine skill edits stay focused on the requested change.

### Evaluate skill description

Use `docs/agents/description-trigger/authoring.md` to author and validate cases. Use `docs/agents/description-trigger/evaluation.md` to evaluate them. Authoring and evaluation never run in the same session, not even through a fresh-context subagent; start a new session for evaluation. The tool's source is in `tools/description-trigger/`.

### Skill audit

Follow `docs/agents/skill-audit.md`.

## Agent skills

### Issue tracker

Issues and specs live in this repo's GitHub Issues, driven by the `gh` CLI. See `docs/agents/issue-tracker.md`.

### Triage labels

Five canonical roles, using the default label strings. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: one `GLOSSARY.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.
