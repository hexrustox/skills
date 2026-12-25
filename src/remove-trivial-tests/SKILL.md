---
name: remove-trivial-tests
description: Remove trivial or low-value tests by reporting each candidate with what it proves and the cost of deleting it, then deleting only the ones you choose and verifying the suite matches baseline.
disable-model-invocation: true
---

# Remove Trivial Tests

Finds tests whose maintenance cost exceeds what they protect, reports them for selection, and deletes what the user chooses. A retained test stays unchanged: for restructuring that preserves claims use `refactor-test-suite`, and for repairing one test body use `writing-tests`. The diff removes only selected tests and test-only support orphaned by their deletion; retained tests, production code, framework, configuration, coverage policy, and CI stay untouched. Evidence for deletion is the test's claim and what existing tests or checks cover, never an induced failure from mutating a test or breaking production code.

## Low-value reasons

- **Vacuous or tautological** — asserts a constant or literal, has no meaningful assertion, or cannot fail on a product defect.
- **Duplicate or subsumed** — another test proves the same or stronger claim with equal or better diagnostics, including every guard and negative effect. Prefer keeping the test whose failure identifies the cause most directly.
- **Platform behavior** — verifies language, framework, or dependency behavior rather than the product's contract.
- **Implementation echo** — asserts private calls, mock call logs outside the seam, or copied internal constants instead of the outcome.
- **Trivial surface** — exercises a getter, constructor, data holder, or pass-through wiring with no branching or logic.
- **Low-value snapshot** — captures broad output whose failure does not identify a behavior worth the maintenance.
- **User-directed** — the user names a test or class of tests as not worth maintaining.

## Workflow

1. **Establish baseline.** Check the version-control working tree, including untracked files. If it is dirty, stop and ask the user to commit or stash the changes. Stop if no version-control baseline exists. Record the starting revision. Read project instructions and any test decisions governing the area. Run each affected test file alone and the suite; record the commands, results, and any known failure signature. Done when the tree is clean at a recorded revision and the outcome to preserve is recorded.

2. **Scope.** Use the tests, files, or concept the user named. Without a direction, let recent changes lead: tests around recently changed production and recently changed tests. Done when the scope is known.

3. **Inventory and classify.** For each test in scope, record its claim—condition, act and seam, expected outcome—and the assertions that evidence it. Check what else covers that claim: another test, a type checker, a compiler, or a framework guarantee. For a duplicate or subsumed candidate, verify the retained test covers every claim, guard, and negative effect with equal or stronger evidence; if it does not, keep the test or report the boundary instead of marking it covered. Mark each test either keep or a candidate with one reason above and one deletion consequence: `Covered by <test or check>`, `No product-specific claim`, or `Accepted coverage loss — removes coverage of <claim> without replacement`. Mark as `Speculative` any candidate where you cannot tell whether it protects a product behavior. Done when every test in scope is classified and every candidate has a claim, reason, and consequence.

4. **Report inline.** Present each candidate with `<file>:<line> — <test name>`, what it proves, why it is low-value, its deletion consequence, and confidence: `Strong`, `Worth exploring`, or `Speculative`. End with a **Top recommendation**, then ask which candidates to delete. Done when the report is in the conversation and no test has changed.

5. **Delete selected.** Remove only the tests the user selected, then remove test-only helpers, fixtures, or data whose last consumer they were. Leave support used by retained tests untouched and leave retained test bodies as they are; report any needed edit to a retained test as outside this skill. Done when the diff removes exactly the selected tests and newly unused test-only support and touches no other file.

6. **Verify.** Run each affected test file alone and the full suite. Compare against the recorded baseline, including known failure signatures. If a deletion causes a new failure or compile error outside dead support, restore that deletion and report it instead of repairing retained tests or production code. Done when outcomes match the baseline alone and in the suite, and the diff leaves production code, framework, configuration, coverage policy, and CI unchanged.

7. **Report the result.** List each deleted test with its deletion consequence, every accepted coverage loss, the files changed, and the verification commands and results. Done when the report names the deleted tests, the accepted coverage losses, and the verification outcome.
