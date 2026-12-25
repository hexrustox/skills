# refactor-test-suite

## Trigger

Invoke when the user explicitly asks to restructure existing tests within a file or across files—splitting, parameterizing, consolidating setup, or reorganizing their placement—without changing what the tests claim.

## Job

Scan the requested tests and map each claim to its seam and evidence. Report each structural candidate with its files, claims, friction, and structural move, settle the chosen structure with the user, then apply only that refactor. Preserve every claim's seam and diagnostic evidence, and keep every test body created or substantially rewritten to the `writing-tests` standard.

Done when:

- every candidate names its files, claims, friction, and structural move;
- the original and resulting claims map one to one;
- every body created or substantially rewritten meets the `writing-tests` standard;
- the affected tests match the recorded baseline alone and in the suite;
- an independent diff review against the clean starting revision finds no claim drift;
- the diff touches only tests and their support code.

## Non-goals

- Adding coverage, changing expected behavior, choosing a seam or test level, or changing the mocking approach.
- Repairing a single test body without changing cross-test structure.
- Deleting low-value or duplicate tests without restructuring surrounding tests.
- Changing production code, test frameworks, configuration, coverage policy, or CI.
- Proving a claim by deliberately breaking production code or mutating a test.
