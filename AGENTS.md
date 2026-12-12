## Skills library

- Locally authored skills live in `src/<name>/`; before creating or modifying one, read `docs/agents/writing-skills.md`.
- Treat `skills-deprecated/` as a read-only archive of previous user-facing skills.
- Treat `.agents/skills/` as read-only; those vendored third-party skills are pinned in `skills-lock.json`.
- A skill that writes a doc for agents to read puts it at `docs/agents/<topic>.md` in the repo where it runs.

## Explicit-request workflows

Run these only when the user asks; routine skill edits stay focused on the requested change.

- **Author or update description-trigger cases:** read `docs/agents/description-trigger/authoring.md`.
- **Evaluate a skill's description:** read `docs/agents/description-trigger/evaluation.md`.
- **Author skill output eval cases:** read `docs/agents/skill-evaluation/authoring.md`.
- **Evaluate a skill's output:** read `docs/agents/skill-evaluation/evaluation.md`.

## Tools

Python tooling lives in `tools/`; `tools/AGENTS.md` has the workspace checks, and `tools/skill-evaluation/AGENTS.md` has the skill-evaluation install, run, unit-test, real-smoke, and verify commands.

## Agent skills

### Issue tracker

Issues and specs live in this repo's GitHub Issues, driven by the `gh` CLI. See `docs/agents/issue-tracker.md`.

### Triage labels

Five canonical roles, using the default label strings. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: one `GLOSSARY.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.
