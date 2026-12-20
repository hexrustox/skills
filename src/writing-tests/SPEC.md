# writing-tests

## Trigger

**Fire when:**
- During a TDD implementation, the behavior and seam are already chosen and the next step is to write or revise the test body.
- The user asks to improve or review existing tests for clear setup, diagnostic assertions, isolation, or deterministic execution.
- A test's construction hides what it checks, depends on shared state or timing, or produces a failure that does not explain what went wrong, and the fix belongs in the test body.

**Do not fire when:**
- Deciding what behavior to test, choosing a seam or test level, choosing what to mock, or establishing or sequencing the red–green loop.
- Changing production behavior, diagnosing a product bug, or deciding whether an observed behavior is correct.
- Setting suite strategy, coverage policy, framework configuration, or CI.

## Job

Given a behavior and seam that are already chosen, produce a test body that makes the claim readable, controls what determines the outcome, and has assertions that can fail informatively. When improving existing tests, repair the construction of each test without changing the behavior it claims to prove. The skill does not establish the red state; it makes a red result meaningful.

It has two entries into that work:

- During TDD, produce the next test body, ready for TDD to run against the unimplemented behavior.
- On an improvement request, revise the requested tests, or report findings when only review was requested. If a repair requires changing the claimed behavior, seam, or mocking approach, name that boundary instead of making the change.

Done when each touched test:

- states its condition and expected outcome in its name;
- makes outcome-relevant data visible and hides only incidental setup;
- shows one act, or a clearly marked workflow—an explicit comment in the test body naming the sequence as one workflow—when the sequence is the behavior;
- asserts the chosen outcome with assertions that distinguish it from a plausible wrong outcome and have an explicit failure message reporting the input, expected value, and actual value;
- reaches the assertion through setup rather than failing incidentally before the outcome is checked;
- creates or controls the state, time, randomness, and external resources it depends on.

## Non-goals

- Choosing which behavior to test, where the seam lies, the test level, or what to mock.
- Red–green sequencing, establishing the red state, or deciding how much to implement.
- Proving a test can fail by deliberately breaking production code, running mutation tests, or otherwise forcing a failed run.
- Avoiding implementation-coupled or tautological tests; those follow from the behavior, seam, and mocking decisions.
- Test suite architecture, coverage targets, test runners, framework setup, and CI.
- Fixing production code or deciding whether observed behavior is a product bug or a requirement change.
