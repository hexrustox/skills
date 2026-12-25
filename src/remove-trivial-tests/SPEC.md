# remove-trivial-tests

## Trigger

Invoke when the user explicitly asks to remove trivial, duplicate, or low-value tests from a test suite.

## Job

Scan the requested tests, then report each low-value candidate with its claim, low-value reason, and deletion consequence. For duplicate candidates, confirm every claim, guard, and negative effect survives in the retained test with equal or stronger evidence, preferring the test whose failure identifies the cause most directly. After the user selects candidates, delete only those tests and any test-only support rendered unused by their deletion.

Done when:

- every candidate names its file, test, claim, low-value reason, and deletion consequence—covered elsewhere, no product-specific claim, or accepted coverage loss;
- the diff removes only the selected tests and test-only support rendered unused by their deletion, and touches no other file;
- the affected tests match the recorded baseline alone and in the suite;
- the final report lists the deleted tests, accepted coverage losses, and the verification command and result.

## Non-goals

- Restructuring, repairing, or rewriting retained tests; those belong to `refactor-test-suite` and `writing-tests`.
- Adding tests, improving coverage, or setting coverage policy.
- Changing production code, test framework, configuration, or CI.
- Proving a test can fail through mutation testing or deliberate production breakage.
- Deleting tests the user has not selected.
