"""Tests for the output-eval result model."""

from __future__ import annotations

import unittest

from output_eval.run import (
    AssertionResult,
    CaseResult,
    LoadState,
    RepeatResult,
    ResultState,
)


def repeat_result(
    *,
    state: ResultState = ResultState.PASS,
    load: LoadState = LoadState.LOADED,
    duration: float = 1.0,
    assertions: tuple[AssertionResult, ...] = (),
    note: str | None = None,
    error: str | None = None,
    diagnostics: tuple[str, ...] = (),
) -> RepeatResult:
    return RepeatResult(
        state=state,
        load=load,
        duration=duration,
        assertions=assertions,
        note=note,
        error=error,
        diagnostics=diagnostics,
    )


class CaseResultTest(unittest.TestCase):
    def test_keeps_repeat_results_in_order_and_sums_their_durations(self) -> None:
        first = repeat_result(duration=1.25)
        second = repeat_result(duration=2.5)

        result = CaseResult(case_id="summarize-invoice", runs=(first, second))

        self.assertEqual(result.case_id, "summarize-invoice")
        self.assertEqual(result.runs, (first, second))
        self.assertEqual(result.duration, 3.75)

    def test_passes_only_when_every_run_passed(self) -> None:
        result = CaseResult(
            case_id="summarize-invoice",
            runs=(
                repeat_result(state=ResultState.PASS),
                repeat_result(state=ResultState.PASS),
            ),
        )

        self.assertIs(result.state, ResultState.PASS)

    def test_fails_when_every_run_is_decisive_and_one_failed(self) -> None:
        result = CaseResult(
            case_id="summarize-invoice",
            runs=(
                repeat_result(state=ResultState.PASS),
                repeat_result(state=ResultState.FAIL),
            ),
        )

        self.assertIs(result.state, ResultState.FAIL)

    def test_error_outranks_failure_and_pass(self) -> None:
        for states in (
            (ResultState.ERROR, ResultState.FAIL),
            (ResultState.FAIL, ResultState.ERROR),
            (ResultState.PASS, ResultState.ERROR),
        ):
            with self.subTest(states=states):
                result = CaseResult(
                    case_id="summarize-invoice",
                    runs=tuple(repeat_result(state=state) for state in states),
                )

                self.assertIs(result.state, ResultState.ERROR)

    def test_loads_only_when_every_run_loaded(self) -> None:
        loaded = CaseResult(
            case_id="summarize-invoice",
            runs=(
                repeat_result(load=LoadState.LOADED),
                repeat_result(load=LoadState.LOADED),
            ),
        )
        partly_errored = CaseResult(
            case_id="summarize-invoice",
            runs=(
                repeat_result(load=LoadState.LOADED),
                repeat_result(load=LoadState.ERROR),
            ),
        )

        self.assertIs(loaded.load, LoadState.LOADED)
        self.assertIs(partly_errored.load, LoadState.ERROR)

    def test_case_result_rejects_an_empty_repeat_tuple(self) -> None:
        with self.assertRaises(ValueError):
            CaseResult(case_id="summarize-invoice", runs=())

    def test_matched_counts_only_passing_repeats(self) -> None:
        result = CaseResult(
            case_id="summarize-invoice",
            runs=(
                repeat_result(state=ResultState.PASS),
                repeat_result(state=ResultState.FAIL),
                repeat_result(state=ResultState.ERROR),
                repeat_result(state=ResultState.PASS),
            ),
        )

        self.assertEqual(result.matched, 2)

    def test_repeat_result_carries_its_detail_fields(self) -> None:
        assertion = AssertionResult(name="output-states-total", value=True)
        result = repeat_result(
            assertions=(assertion,),
            note="a note",
            error="an error",
            diagnostics=("a diagnostic",),
        )

        self.assertEqual(result.assertions, (assertion,))
        self.assertEqual(result.note, "a note")
        self.assertEqual(result.error, "an error")
        self.assertEqual(result.diagnostics, ("a diagnostic",))


if __name__ == "__main__":
    unittest.main()
