# Translation Rules

A code spec is a translation, not a transcript. It says what the code does in the terms a reader needs to predict behavior, diagnose a failure, or change the code safely. These rules turn source into claims.

## Read in this order

1. The applicable `GLOSSARY.md` and the ADRs in the area. Use the project's words; do not invent synonyms.
2. The entry points: exported functions, commands, endpoints, event handlers, jobs.
3. The tests. They are the clearest statement of intended behavior and the contract the code is expected to keep.
4. Schema, types, migrations, and config. They encode state, defaults, and constraints.
5. The main flow, then the error paths, retries, and side effects.
6. Feature flags and environment-dependent branches.

Comments and names are hints, not evidence. If the code and a comment disagree, the code wins; flag the stale comment if it matters.

## Write claims, not descriptions

A claim is one testable sentence:

> When `<trigger>`, `<actor>` `<does>`, producing `<observable result>`; on `<failure>`, `<observable failure>`.

- Present tense, active voice, one claim per sentence.
- Name the symbol in backticks when it helps the reader find the evidence.
- A claim must be provable from a symbol, test, or schema. If you cannot point to the evidence, it is an open question.
- Prefer the smallest claim that is still useful. "The service validates the coupon" is weaker than "An unknown code fails with `unknown_code` before any state is read."

## The equivalent-rewrite test

If an equivalent rewrite of the implementation would falsify the sentence, the sentence is too close to the code. Move up to the behavior:

- Bad: "`redeem` loops over `coupon.rules` and calls `matches` on each."
- Good: "A coupon applies only when every rule in its `rules` list matches the cart."

Keep implementation detail only when it is part of the contract: a performance bound, a transaction boundary, an ordering guarantee, a wire format, or a constraint imposed by an external system.

## What earns a sentence

Include:

- Invariants and constraints that must always hold.
- State transitions and lifecycle.
- Ordering, transaction boundaries, and atomicity.
- Idempotency, retries, timeouts, and partial failure.
- Permissions, authentication, and authorization checks.
- Side effects: events, emails, writes, cache invalidation.
- Error mapping: what the caller sees for each failure.
- Concurrency and duplicate handling.
- The surprising or easy-to-get-wrong behavior.

Cut:

- Syntax, control flow, and file tours.
- Every branch and every getter.
- Restated types, fields, and docstrings.
- Library internals and framework boilerplate.
- Test case lists; link the test file instead.
- History, future plans, and marketing adjectives.

## Use the diff to decide what to change

| Diff | Prose action |
| --- | --- |
| Rename, move, extract, inline, format | Usually none; bump the fingerprint after reviewing. Update anchors if a symbol or file moved. |
| Changed condition, default, order, side effect, error, timeout | Update the affected claim and any invariant or failure row. |
| Behavior added or removed | Add or remove the claim; adjust `covers:` if the boundary changed. |
| Symbol or file renamed | Update backticked anchors and Sources; update `covers:` if a path moved. |
| Covered file deleted | Remove its claims; narrow `covers:`. If the whole behavior is gone, delete the spec. |
| New file under `covers:` | Decide whether it adds behavior; add claims or narrow the coverage. |
| Generated or vendored churn | Exclude it from `covers:`; document the source of truth instead. |

A refactor that changes no behavior still bumps the fingerprint. That is deliberate: the commit records that someone looked and the prose is still true.

## Contradictions: code wins, but surface the bug

- The spec describes **current behavior**, not intended behavior. When code and spec disagree, update the spec.
- When code and tests, the old spec, the change spec, or the grilling decisions disagree, describe what the code does and put the contradiction in Open questions. Name the evidence: the failing test, the issue number, the old claim.
- Never document unimplemented behavior as if it shipped. If the change spec promised it and the code does not do it, that is a gap to report.

## Using a change spec or issue

Read it for the list of intended behaviors and the decisions behind them. Then verify each one against code. Document the behaviors that exist; list the rest as gaps. Do not copy user stories, acceptance criteria, or implementation decisions into the code spec; those belong to the change.

Move durable rationale to an ADR and link it from Boundaries or Purpose. A code spec that explains "why we chose Postgres" is a second ADR.

## Edge cases

- **Feature flags.** Describe the behavior under each live state, and name the flag. If a branch is permanently on or off, say so and treat the other as dead.
- **Generated code.** Do not cover it. Cover the source it is generated from, and say so in Boundaries.
- **Dead code.** Do not document it as live behavior. Flag it in Open questions or the report; if it is unreachable, say why.
- **Machine-readable contracts.** OpenAPI, protobuf, and JSON Schema are sources of truth. Describe the behavior behind them and link the file; do not duplicate the field list.
- **Config and environment.** If a claim depends on a config default or a schema constraint, include that file in `covers:`. The fingerprint cannot see changes outside coverage.
- **Untracked scratch files.** The fingerprint includes untracked, non-ignored files under `covers:`. Ignore scratch outputs or narrow coverage so temporary files do not make the spec stale.
- **Dependencies.** A library upgrade can change behavior without changing a covered file. Run a full audit after dependency, runtime, or infrastructure changes: reread the whole spec against the code, not just the diff.
- **Merges and squashes.** The fingerprint is content-based and survives history rewrites, but if both sides changed the spec, recompute after resolving. Never hand-merge `verified:`.
- **Pre-commit formatting.** Take the fingerprint after the code is in its final form. A hook that reformats covered code after `--write` makes the spec stale immediately.
- **Overlapping specs.** One behavior, one owner. If `covers:` overlaps another spec, link the other spec instead of duplicating the claim. If two specs describe the same behavior, merge them or split the behavior.

## Style

- Short paragraphs; tables for state transitions and failure modes.
- Backticks for symbols, files, flags, and error codes.
- Relative Markdown links for ADRs, glossaries, and adjacent specs.
- Define a module-local term at first use. Do not create a second glossary.
- No line numbers, no code blocks, no secrets.
- Write for the person who will debug this module at 2am.
