# find-low-value-tests

## Trigger

Invoke when the user explicitly asks to find, audit, or review tests for low value in a given scope.

## Job

Inspect the tests in the requested scope and classify each as keep or a low-value candidate. Report each candidate with its claim, low-value reason, removal consequence, and confidence, then stop.

Done when:

- every test in scope is classified as keep or candidate;
- every candidate names its file, test, claim, low-value reason, removal consequence—covered elsewhere, no product-specific claim, or coverage that would be lost without replacement—and confidence;
- the report ends with a top recommendation and no deletion prompt;
- no project file has changed.

## Non-goals

- Deleting or editing tests or test-only support.
- Restructuring, repairing, or rewriting tests.
- Adding tests, improving coverage, or setting coverage policy.
- Changing production code, test framework, configuration, or CI.
- Proving a test can fail through mutation testing or deliberate production breakage.
- Planning or carrying out test cleanup.
