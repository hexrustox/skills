---
name: writing-tests
description: Build or repair a test body so its setup is visible, its assertions are diagnostic, and its execution is isolated. Use while writing or revising the next test in a TDD cycle, or when asked to improve or review tests.
---

# Writing Tests

Builds or repairs the body of a test after the behavior and seam are chosen. TDD supplies the red run; this skill makes that run readable, controlled, and informative. Do not establish a red run by temporarily breaking production code, mutating tests, or otherwise forcing a failed run; when asked to do that, decline that part and name it as outside test-body work.

## Entry points

**Writing in a TDD cycle.** Turn the chosen behavior at the chosen seam into the next test body, ready for TDD to run.

**Improving tests.** Repair the requested tests without changing what each claims to prove. If a repair requires changing the claimed behavior, seam, or mocking approach, stop and name that boundary. When only review is requested, report findings and leave the tests unchanged.

## Build the test body

1. **Name the claim.** Use the suite's established naming grammar; where none exists, use `<condition> <expected outcome>`. Write it in the project's vocabulary. Done when the name alone tells a reader what failed, even if production methods are later renamed.

2. **Arrange the world.** Prefer DAMP over DRY: inline what explains the claim, extract only incidental repetition, and never share mutable fixtures. Create a fresh fixture and make the values that determine the outcome visible and named. Keep the data minimal; use a literal when it is clearer than a builder, and keep one-off outcome-determining data in the test instead of adding a data framework. Keep outcome-determining values in the test body; move required but outcome-irrelevant fields such as IDs, names, or labels out of the main body into a small local helper, factory, or defaults. Helpers and builders may hide only incidental setup, never outcome-determining values, the act, or the assertion. Assertions in arrange are precondition guards only. Done when a reader can trace each input to the outcome without opening another file.

3. **Act once.** Make one call exercise the behavior. When the sequence itself is the claim, mark one observable phase per step. Assert between steps only when the intermediate state is part of that claim. Done when the act is obvious without reading a helper.

4. **Assert with evidence.** Assert the chosen outcome with specific matchers. The assertion distinguishes the right outcome from a plausible wrong one. Every assertion—including precondition guards—must produce a single explicit failure message that contains the outcome-determining input, the expected value, and the actual value. Do not rely on a bare assertion or on runner introspection. When the assertion or testing framework would print its own default message or values, override or suppress that default output so the failure shows the explicit message without duplicate or overlapping output. Multiple assertions may describe facets of one outcome: group them so one failure does not hide another, and split assertions that would send fixes to different places. On an error path, assert the error's identifying properties and any effect that must not occur. When an assertion observes a test double, assert the resulting state or outcome through the seam; assert call count or order only when that interaction is the claim. Done when an incorrect result fails at an assertion whose explicit message explains the input, expected value, and actual value.

5. **Control what varies.** Create or inject clocks, random generators, external services, files, and concurrency. Await the condition or advance controlled time rather than sleeping. Isolate mutable state and clean up in teardown even after failure. Treat intermittent failure as a defect: find the shared state, timing, or contention cause; retries and sleeps mask it. Done when the test does not depend on another test, run order, wall-clock timing, or leftover state.

Parameterized tests vary input for the same behavior. Name and diagnose each row independently; use separate tests when setup or assertions differ.

## Repair existing tests

Read the test's claim, then repair only the construction that obscures or destabilizes it. Preserve the expected outcome; changing it belongs to the work that chose the behavior.

| Symptom | Repair |
| --- | --- |
| The name describes a method or scenario without an outcome. | Restate it as condition plus expected outcome. |
| The outcome depends on data hidden in a fixture, global, file, or helper. | Put the outcome-determining values in the body; move required but outcome-irrelevant fields such as IDs and names into a small local helper, factory, or defaults, and leave only incidental setup hidden. |
| The body branches or loops around the behavior. | Split into separate tests, or parameterize rows that share one behavior and differ only in input. |
| The failure says only that an assertion failed, omits the input, or accepts many values. | Use a specific matcher, assert the identifying fields, and give the assertion an explicit failure message containing the input, expected value, and actual value. |
| The test passes alone but fails in the suite, or relies on a sleep or the clock. | Give it fresh state, control the varying resource, await the condition, and clean up. |
| A snapshot is regenerated until green. | Read the diff, keep the snapshot small and deterministic, and assert important properties directly. |

On a review-only request, lead with `**Verdict:** pass | revise` and `**Claim:** <one sentence>`. Pass means every construction criterion holds; otherwise revise. Report each finding as `<file>:<line> — <defect>. <effect on diagnosis or reliability>. <repair>.` Leave the tests unchanged. When the right repair depends on unverified behavior, name the evidence that would settle it and stop at the report.

## Done

Each touched test has a claim-shaped name, visible outcome-relevant data, an obvious act, a diagnostic assertion on the chosen outcome whose explicit failure message reports the input, expected value, and actual value, and controlled state, time, and resources. An improved test passes without weakening what it claims. Any needed change to behavior, seam, or mocking approach is reported outside this skill.
