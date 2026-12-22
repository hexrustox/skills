"""Direct tests at the output-eval transcript policy seam."""

from __future__ import annotations

import unittest

from opencode_adapter import (
    OpenCodeRunOutcome,
    OtherSkillCall,
    TargetCallResult,
    Termination,
    TimeoutObservation,
)
from output_eval.transcript import LoadResult, interpret_transcript

SKILL_ID = "my-skill"


def outcome(
    target_call: TargetCallResult = TargetCallResult.ABSENT,
    *,
    target_error: str | None = None,
    timeout: TimeoutObservation | None = None,
    returncode: int = 0,
    other_skills: tuple[OtherSkillCall, ...] = (),
    run_errors: tuple[str, ...] = (),
    malformed: bool = False,
) -> OpenCodeRunOutcome:
    return OpenCodeRunOutcome(
        target_call=target_call,
        target_error=target_error,
        timeout=timeout,
        returncode=returncode,
        other_skills=other_skills,
        run_errors=run_errors,
        malformed=malformed,
    )


TIMEOUT = TimeoutObservation(limit=30, termination=Termination.SIGTERM)
TIMEOUT_ERROR = "target role timed out after 30s; sent SIGTERM"


class TargetCallPolicyTest(unittest.TestCase):
    def test_target_error_is_not_loaded(self) -> None:
        result = interpret_transcript(
            outcome(TargetCallResult.ERROR, target_error="denied"),
            SKILL_ID,
        )

        self.assertEqual(
            result,
            LoadResult(
                loaded=False,
                error="target skill call failed: denied",
            ),
        )

    def test_incomplete_target_call_is_not_loaded(self) -> None:
        result = interpret_transcript(outcome(TargetCallResult.INCOMPLETE), SKILL_ID)

        self.assertEqual(
            result,
            LoadResult(
                loaded=False,
                error="target skill call did not reach a terminal status",
            ),
        )

    def test_completed_target_call_loads(self) -> None:
        result = interpret_transcript(outcome(TargetCallResult.COMPLETED), SKILL_ID)

        self.assertEqual(result, LoadResult(loaded=True))

    def test_clean_run_without_target_call_reports_not_loaded(self) -> None:
        result = interpret_transcript(outcome(), SKILL_ID)

        self.assertEqual(
            result,
            LoadResult(
                loaded=False,
                error="target skill my-skill was not loaded",
            ),
        )


class RunErrorPolicyTest(unittest.TestCase):
    def test_run_error_without_completed_call_is_not_loaded(self) -> None:
        result = interpret_transcript(
            outcome(run_errors=("OpenCode failed",)),
            SKILL_ID,
        )

        self.assertEqual(
            result,
            LoadResult(
                loaded=False,
                error="OpenCode failed",
                diagnostics=("OpenCode failed",),
            ),
        )

    def test_run_error_after_completed_target_call_remains_a_diagnostic(self) -> None:
        result = interpret_transcript(
            outcome(
                TargetCallResult.COMPLETED,
                run_errors=("first", "second"),
            ),
            SKILL_ID,
        )

        self.assertEqual(
            result,
            LoadResult(
                loaded=True,
                diagnostics=("first", "second"),
            ),
        )

    def test_run_error_after_completed_call_can_combine_with_a_note(self) -> None:
        result = interpret_transcript(
            outcome(
                TargetCallResult.COMPLETED,
                returncode=2,
                run_errors=("OpenCode failed",),
            ),
            SKILL_ID,
        )

        self.assertEqual(
            result,
            LoadResult(
                loaded=True,
                note="OpenCode exited with 2 after the target skill call",
                diagnostics=("OpenCode failed",),
            ),
        )

    def test_incomplete_call_outranks_run_error(self) -> None:
        result = interpret_transcript(
            outcome(
                TargetCallResult.INCOMPLETE,
                run_errors=("OpenCode failed",),
            ),
            SKILL_ID,
        )

        self.assertEqual(
            result,
            LoadResult(
                loaded=False,
                error="target skill call did not reach a terminal status",
                diagnostics=("OpenCode failed",),
            ),
        )


class TimeoutPolicyTest(unittest.TestCase):
    def test_timeout_after_completed_target_call_still_fails(self) -> None:
        result = interpret_transcript(
            outcome(TargetCallResult.COMPLETED, timeout=TIMEOUT),
            SKILL_ID,
        )

        self.assertEqual(
            result,
            LoadResult(
                loaded=True,
                error=TIMEOUT_ERROR,
            ),
        )

    def test_timeout_before_target_call_fails(self) -> None:
        result = interpret_transcript(outcome(timeout=TIMEOUT), SKILL_ID)

        self.assertEqual(
            result,
            LoadResult(
                loaded=False,
                error=TIMEOUT_ERROR,
            ),
        )

    def test_timeout_with_incomplete_target_call_fails(self) -> None:
        result = interpret_transcript(
            outcome(TargetCallResult.INCOMPLETE, timeout=TIMEOUT),
            SKILL_ID,
        )

        self.assertEqual(
            result,
            LoadResult(
                loaded=False,
                error=TIMEOUT_ERROR,
            ),
        )

    def test_timeout_outranks_target_call_error(self) -> None:
        result = interpret_transcript(
            outcome(
                TargetCallResult.ERROR,
                target_error="denied",
                timeout=TIMEOUT,
            ),
            SKILL_ID,
        )

        self.assertEqual(
            result,
            LoadResult(
                loaded=False,
                error=TIMEOUT_ERROR,
            ),
        )

    def test_timeout_outranks_nonzero_exit_after_completed_call(self) -> None:
        result = interpret_transcript(
            outcome(
                TargetCallResult.COMPLETED,
                timeout=TIMEOUT,
                returncode=143,
                run_errors=("late error",),
            ),
            SKILL_ID,
        )

        self.assertEqual(
            result,
            LoadResult(
                loaded=True,
                error=TIMEOUT_ERROR,
                diagnostics=("late error",),
            ),
        )

    def test_timeout_reports_limit_and_sigkill_termination(self) -> None:
        result = interpret_transcript(
            outcome(
                timeout=TimeoutObservation(limit=0.5, termination=Termination.SIGKILL)
            ),
            SKILL_ID,
        )

        self.assertEqual(
            result,
            LoadResult(
                loaded=False,
                error="target role timed out after 0.5s; sent SIGTERM, then SIGKILL",
            ),
        )


class ExitStatusPolicyTest(unittest.TestCase):
    def test_nonzero_exit_without_target_call_is_not_loaded(self) -> None:
        result = interpret_transcript(outcome(returncode=1), SKILL_ID)

        self.assertEqual(
            result,
            LoadResult(
                loaded=False,
                error="OpenCode exited with 1 without loading my-skill",
            ),
        )

    def test_nonzero_exit_after_completed_target_call_loads_with_note(self) -> None:
        result = interpret_transcript(
            outcome(TargetCallResult.COMPLETED, returncode=2),
            SKILL_ID,
        )

        self.assertEqual(
            result,
            LoadResult(
                loaded=True,
                note="OpenCode exited with 2 after the target skill call",
            ),
        )


class MalformedPolicyTest(unittest.TestCase):
    def test_malformed_input_without_target_call_is_not_loaded(self) -> None:
        result = interpret_transcript(outcome(malformed=True), SKILL_ID)

        self.assertEqual(
            result,
            LoadResult(
                loaded=False,
                error="transcript contained a malformed line",
            ),
        )

    def test_malformed_input_after_completed_target_call_still_loads(self) -> None:
        result = interpret_transcript(
            outcome(TargetCallResult.COMPLETED, malformed=True),
            SKILL_ID,
        )

        self.assertEqual(result, LoadResult(loaded=True))


class DiagnosticsPolicyTest(unittest.TestCase):
    def test_other_skill_calls_are_diagnostics_without_deciding_the_verdict(
        self,
    ) -> None:
        result = interpret_transcript(
            outcome(
                other_skills=(
                    OtherSkillCall("loaded-skill", "completed"),
                    OtherSkillCall("failed-skill", "error"),
                    OtherSkillCall("pending-skill", "running"),
                ),
            ),
            SKILL_ID,
        )

        self.assertEqual(
            result,
            LoadResult(
                loaded=False,
                error="target skill my-skill was not loaded",
                diagnostics=(
                    "other skill loaded: loaded-skill",
                    "other skill call failed: failed-skill",
                    "other skill call: pending-skill (running)",
                ),
            ),
        )

    def test_other_skill_calls_and_run_errors_keep_their_wording_and_order(
        self,
    ) -> None:
        result = interpret_transcript(
            outcome(
                other_skills=(
                    OtherSkillCall("loaded-skill", "completed"),
                    OtherSkillCall("failed-skill", "error"),
                    OtherSkillCall("pending-skill", "running"),
                ),
                run_errors=("OpenCode failed",),
            ),
            SKILL_ID,
        )

        self.assertEqual(
            result,
            LoadResult(
                loaded=False,
                error="OpenCode failed",
                diagnostics=(
                    "other skill loaded: loaded-skill",
                    "other skill call failed: failed-skill",
                    "other skill call: pending-skill (running)",
                    "OpenCode failed",
                ),
            ),
        )


if __name__ == "__main__":
    unittest.main()
