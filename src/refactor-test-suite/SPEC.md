# refactor-test-suite

## Trigger

Invoke when the user explicitly asks to restructure existing tests within a file or across files—splitting, parameterizing, consolidating setup, or reorganizing their placement—without changing what the tests claim.

## Job

Present claim-preserving test refactors as an inline report, settle the chosen structure with the user, then apply it so every claim retains its seam and diagnostic evidence while each resulting test body still satisfies `writing-tests`.

Done when the original and resulting claims map one to one, every touched body meets `writing-tests`, the affected tests run with the same outcome as the baseline alone and in the suite, an independent diff review against the clean starting revision finds no claim drift, and only tests and their support code changed.

## Non-goals

- Adding coverage, changing expected behavior, choosing a seam or test level, or changing the mocking approach.
- Repairing a single test body without changing cross-test structure; that belongs to `writing-tests`.
- Changing production code, test frameworks, configuration, coverage policy, or CI.
- Proving a claim by deliberately breaking production code or mutating a test.
