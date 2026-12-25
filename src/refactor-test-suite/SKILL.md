---
name: refactor-test-suite
description: Scan existing tests for structural friction, report claim-preserving refactors in the session, then refactor the one you choose.
disable-model-invocation: true
---

# Refactor Test Suite

Restructure existing tests within or across files without changing what they prove. `writing-tests` builds one test body and stops at cross-test structure; this skill owns that structure and keeps `writing-tests` as the acceptance bar for every resulting body. Standalone deletion of low-value tests belongs to `remove-trivial-tests`; removing a duplicate here is only a structural move.

A **claim** is what a test proves: its condition, expected outcomes, the seam where the act crosses, guards, and required negative effects. Its evidence is the assertions and messages that distinguish the outcome from a plausible wrong one. A refactor changes arrangement, names, grouping, or execution while preserving every claim at equal or greater evidentiary strength.

A passing run confirms that the tests execute. The claim mapping and baseline runs prove that the refactor preserved them; preservation is never proved by breaking production code or mutating a test.

## Workflow

1. **Confirm a clean baseline.** Check the version-control working tree, including untracked files. If it is dirty, stop and ask the user to commit or stash the changes. Stop if no version-control baseline exists. Record the starting revision for the final review. Done when the tree is clean at a recorded revision.

2. **Scope the work.** Use the tests, files, or concept the user named. Without a direction, let recent changes lead: tests around recently changed production and recently changed tests. Read project vocabulary and any test decisions that govern the area. Done when the scope is known.

3. **Run the baseline.** Run the affected tests and record the command and result. Green is the clean baseline; a known failure must keep the same failure signature. Done when the outcome to preserve is recorded.

4. **Map the claims.** For each test in scope, record its condition, act and seam, expected outcomes, assertion facets, precondition guards, and negative effects. Done when every assertion belongs to a named claim and no test has an unexplained outcome.

5. **Find candidates.** Look for hidden arrangement, several claims under one act, identical claim shapes repeated by input, fixture chains and helpers that hide outcome-bearing data, history-shaped file grouping, and state shared across tests. Apply the deletion test to a suspected helper: removing it should either concentrate incidental setup across its consumers or reveal that it was hiding part of the claim. Done when each candidate names its files, claims, friction, and structural move.

6. **Report in the session.** Present each candidate inline with files, claims, friction, structural move, compact before/after code, and what remains preserved. Give it `Strong`, `Worth exploring`, or `Speculative`. End with a **Top recommendation**, then ask which candidate to explore. Done when the report is in the conversation and no test has changed.

7. **Settle the chosen structure.** Use the `grilling` skill to work through claim boundaries, names, helper scope, file ownership, and framework constraints. Stop and name the boundary if preserving a claim would require changing behavior, seam, mocking approach, or production code. Done when the chosen move and every placement and sharing decision are settled.

8. **Refactor and verify.** Apply the move below, then load `writing-tests` for every test body created or substantially rewritten. Map the old claims to their surviving counterparts before trusting a run. Run each affected test alone and with the suite; match the baseline outcome, including the recorded failure signature. Confirm the diff touches only tests and test support. Done when every touched body meets `writing-tests`, both runs match the baseline, and the diff leaves production code, test framework, configuration, coverage policy, and CI unchanged.

9. **Review the diff independently.** Dispatch a fresh-context, read-only subagent with the recorded starting revision. Have it compare the working tree against that revision using version control, read the full original and current files to reconstruct each claim, follow tests that moved or were renamed, and compare conditions, expected values, assertion strength and messages, guards, negative effects, doubles, seams, and isolation. It reports `pass` or `revise`, with each finding as `<file>:<line> — <claim change>. <evidence>`. It does not propose further refactors, assess coverage, edit files, or force failures. Repair any drift, rerun the affected tests, and obtain a fresh pass. Done when the reviewer confirms every original claim survives with its evidence.

## Structural moves

**Split a test.** Give each independent claim its own test, name, act, and assertions. A sequence that is itself the claim keeps one test with the explicit workflow comment required by `writing-tests`. Carry over every guard, assertion facet, and negative effect. Share only incidental arrangement; do not reproduce unused setup in every result.

**Parameterize tests.** Combine only cases with one claim shape: the same act, outcome, and assertion logic, differing only in input and expected value. Each row must identify its condition and produce the explicit failure message with that row's input, expected value, and actual value. Keep cases separate when arrangement, act, assertion logic, or the reason the condition matters differs. A case table that hides why a case matters defeats DAMP; leave those tests separate.

**Extract or share setup.** Deduplicate incidental construction only. A helper takes outcome-determining values as arguments, returns fresh state, and names the world it builds; the act and assertions stay in the test. Start in the same file. Share across files after a second real consumer needs the same construction, and put the helper beside those consumers rather than in a generic support pile. Keep helpers that hide outcome-bearing setup out of the refactor.

**Relocate or regroup tests.** Group tests by the domain concept or seam a maintainer seeks. File size and production file layout are weak reasons to split or merge files. Move tests without combining their claims; extracting their shared setup is a separate candidate.

**Make shared state fresh.** Replace module-level, suite-level, or order-dependent mutable setup with a fresh fixture for each test, and clean it up even after failure. This move owns fixture lifetime and topology; controlling time, randomness, or an external resource inside one test belongs to `writing-tests`. Stop if the production interface cannot supply a fresh instance.

**Consolidate duplicate claims.** Remove a duplicate only when every claim it proves survives elsewhere with equal or stronger evidence, including guards and negative effects. Prefer keeping the test whose failure identifies the cause most directly.

Across every move, preserve expected outcomes, assertion strength, seam, test level, and mocking approach, and add no coverage. Adding coverage or changing those is new work, not a refactor.
