# remove-trivial-tests

## Trigger

Invoke when the user explicitly asks to remove, prune, or delete trivial or low-value tests from a test suite.

## Job

Scan the requested tests, report each low-value candidate with what it proves, why it is low-value, and what deleting it costs, then delete only the candidates the user selects while leaving retained tests, production code, and test configuration unchanged.

Done when every candidate names its file, test, claim, low-value reason, and deletion consequence—covered elsewhere, no product-specific claim, or accepted coverage loss—only selected tests and test-only support rendered unused by their deletion are removed, affected tests and the suite match the recorded baseline, and the final report lists deleted tests, accepted coverage losses, and the verification command and result.

## Non-goals

- Restructuring, repairing, or rewriting retained tests; those belong to `refactor-test-suite` and `writing-tests`.
- Adding tests, improving coverage, or setting coverage policy.
- Changing production behavior, test framework, configuration, or CI.
- Proving a test can fail through mutation testing or deliberate production breakage.
- Deleting tests the user has not selected.
