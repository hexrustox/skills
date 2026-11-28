---
name: code-spec
description: "Create, update, or check a code spec: a present-tense prose translation of a module's code, stored in docs/specs/ and verified against the source."
disable-model-invocation: true
compatibility: Requires git and Python 3.11+ for scripts/spec_status.py.
---

# Code Spec

A **code spec** is a present-tense prose translation of a module's code, stored in the repository. It tells a reader what the code does, what it guarantees, and how it fails without making them read every line.

A code spec describes behavior that exists; if the behavior does not exist yet, there is nothing to translate.

## Definitions

- **Code spec** — the file under `docs/specs/`; a present-tense, behavior-level translation of the module as it exists now, derived from code and tests. It covers the current whole, not just recent changes, and is not a line-by-line transcript.
- **Change spec** — a proposal for behavior that does not exist yet.
- **Coverage** — the `covers:` pathspecs in the spec's frontmatter; the code the prose is responsible for.
- **Fingerprint** — the `verified:` SHA-256 of the covered files at the last review. It proves freshness, not correctness.
- **Stale** — a covered file changed since the fingerprint was written.
- **Claim** — one testable sentence about behavior. Each claim must be provable from a symbol or test.
- **Audit** — a full re-read of the spec against the code, not just a fingerprint check.
- **Entry point** — the public function, command, endpoint, event handler, or job through which callers reach the module.
- `<skill-dir>` — the directory containing this `SKILL.md`.

## Modes

Treat "create", "write", "document", "update", "refresh", and "sync" as `sync`. Use `check` only when the user wants a read-only report.

This skill edits the target spec and its fingerprint only; it does not edit other skills or `AGENTS.md`.

Run the bundled script with a Python 3.11+ interpreter. If `python3` is not on `PATH`, use the repository's runner, such as `uv run python`, `poetry run python`, or the project's dev shell.

### `sync` — make the spec true

1. **Resolve the target.** Use the spec named by the user, or match the changed code against existing `covers:` pathspecs. If no spec covers the area, create one. If the target is still ambiguous, list the specs and ask. One spec per run.
   - Choose a coherent module boundary: a deep module with a small interface, not a directory tree. Name the file after the domain (`docs/specs/checkout.md`), not the folder.
   - If the repo has no specs and the user wants to start, propose a short map of candidate domains and write one pilot. Do not document the whole repo in one run.
   Done when you can name the spec file and the code paths it owns.

2. **Check for drift (existing specs only).** Run `python3 <skill-dir>/scripts/spec_status.py docs/specs/<name>.md` from the target repository root. If the file does not exist, continue to step 3. If it reports `ok` and the user did not ask for an audit, report and stop. Exception: a dependency, runtime, infrastructure, or config change can alter behavior outside coverage, so treat it as an audit even when the fingerprint is `ok`. If it reports `malformed`, repair the frontmatter first. If it reports `stale`, `unverified`, or `empty`, find the base commit with `git log -1 --format=%H -- docs/specs/<name>.md`. If a base exists, inspect `git diff <base>..HEAD -- <covers>` and `git status -- <covers>`, and check `git log --oneline -10 -- <covers>` for changes that landed before the spec's last commit. If no base exists, read the whole covered code. Read the changed files and the affected sections.
   Done when you know whether the spec is current and, if not, which covered files changed.

3. **Read the evidence.** Read the applicable `GLOSSARY.md` (root, or the one named by `GLOSSARY-MAP.md`), the ADRs in the area, then the code: entry points, tests, schema and types, the main flow, error paths, and config or feature flags. Comments and names are hints, not evidence. If the repo documents a cheap test command, run the tests that cover the module before treating its behavior as settled.
   Done when every claim you plan to write has a symbol, test, or schema that proves it.

4. **Write or update the prose.** For a new spec, follow [references/spec-template.md](references/spec-template.md). For an existing spec, update only the claims affected by the change. Read [references/translation-rules.md](references/translation-rules.md) before drafting, and whenever a diff is ambiguous, a bug is suspected, or code was renamed or deleted.
   Done when every section is present or explicitly not applicable, and every claim is verified.

5. **Audit the claims.** Re-read the spec against the code using a fresh-context subagent, for both new and existing specs. Give it only the spec path and the `covers:` paths; ask it to name the symbol, test, or schema behind every sentence and report any claim it cannot prove. It must not edit. If no subagent is available, do the re-read yourself in a separate pass and say so in the report. Remove or move unsupported claims to Open questions.
   Done when no claim is inferred from a name, comment, or guess.

6. **Write the fingerprint.** Run `python3 <skill-dir>/scripts/spec_status.py --write docs/specs/<name>.md` from the target repository root after all code edits are final. If the repository runs a formatter or pre-commit hook that rewrites covered files, run it on those files first (for example, `pre-commit run --files <covered files>`); if a hook changes a covered file afterward, rerun `--write`. If you cannot run the hooks, report that the fingerprint must be recomputed after the user commits. Never hand-edit `verified:`.
   Done when the script reports `written` or `ok` with no `deleted` detail.

### `check` — report drift

Run `python3 <skill-dir>/scripts/spec_status.py` from the target repository root, or pass spec paths. The script reports `ok`, `stale`, `unverified`, `empty`, or `malformed`, and exits nonzero unless every spec is `ok`. Report its output; do not edit.

A green check means the covered files have not changed since verification. It does not mean the prose is correct; that is what the claim audit in `sync` step 5 is for.

## Hard rules

- **Code wins.** When the spec and the code disagree, the code is the truth about current behavior. Update the spec. If the code looks wrong, describe what it does and put the contradiction in Open questions with the evidence; do not document intended behavior as if it shipped.
- **Behavior, not syntax.** Describe what callers observe: contract, invariants, ordering, state, side effects, failures. An equivalent rewrite should leave the spec true. Omit file tours, every branch, restated types, library internals, and code blocks.
- **Anchor, don't transcribe.** Name entry points, types, and tests in backticks. Use file-level paths in Sources, never line numbers.
- **No second glossary, no second ADR.** Use the project's domain terms. Link the ADR for durable rationale instead of restating it. Define a module-local term at first use.
- **Present tense, no history.** No changelog, no user stories, no acceptance criteria, no future work. The spec is a snapshot, not a plan.
- **Open questions are honest.** A genuine unknown stays in Open questions with the evidence needed to settle it. Never fill a gap with a plausible guess.
- **No secrets or customer data.** Do not quote tokens, credentials, internal URLs, or personal data.
- **The fingerprint is not a review.** Never run `--write` without reading the changed evidence. If you cannot verify a claim, leave the fingerprint untouched and report the gap.

## Report

For `sync`:

```markdown
## Code spec
- Mode: sync
- Target: `docs/specs/<name>.md` (created | updated | verified | deleted)
- Coverage: `<n>` files
- Sections changed: `<...>` or none
- Fingerprint: `<old>` → `<new>` or unchanged
- Contradictions: none or `<claim> — <evidence>`
- Open questions: none or `<question> — <evidence needed>`
```

For `check`, report the script's output and one line naming the specs that need `sync`.

## Checklist

- [ ] The spec covers one coherent module or behavior slice, not a file dump.
- [ ] `covers:` matches the code the prose describes; no claim describes uncovered code.
- [ ] Every claim is verified by a symbol, test, or schema; none is inferred from a name or comment.
- [ ] Purpose, Interface, Behavior, State and invariants, Failure semantics, Boundaries, and Sources are covered or explicitly not applicable.
- [ ] Open questions are genuine and carry the evidence needed.
- [ ] Domain terms match the applicable glossary; ADRs are linked, not restated.
- [ ] Present tense; no history, plan, user stories, or acceptance criteria.
- [ ] No line numbers, code dumps, secrets, or customer data.
- [ ] `spec_status.py` reports `ok` or `written`, or the spec was deleted.
- [ ] The report is emitted.
