"""Direct tests at the description-trigger transcript policy seam."""

from __future__ import annotations

from description_trigger.transcript import TranscriptResult, interpret_transcript
from opencode_adapter import (
    OpenCodeRunOutcome,
    OtherSkillCall,
    TargetCallResult,
    Termination,
    TimeoutObservation,
)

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
TIMEOUT_DIAGNOSTIC = "probe timed out after 30s; sent SIGTERM"


# TargetCallPolicyTest


def test_target_error_is_undecidable() -> None:
    result = interpret_transcript(
        outcome(TargetCallResult.ERROR, target_error="denied"),
        SKILL_ID,
    )

    assert result == TranscriptResult(
        actual=None,
        error="target skill call failed: denied",
    )


def test_target_error_is_reported_before_nonzero_exit() -> None:
    result = interpret_transcript(
        outcome(
            TargetCallResult.ERROR,
            target_error="denied",
            returncode=1,
        ),
        SKILL_ID,
    )

    assert result == TranscriptResult(
        actual=None,
        error="target skill call failed: denied",
    )


def test_incomplete_target_call_is_undecidable() -> None:
    result = interpret_transcript(outcome(TargetCallResult.INCOMPLETE), SKILL_ID)

    assert result == TranscriptResult(
        actual=None,
        error="target skill call did not reach a terminal status",
    )


def test_incomplete_target_call_with_timeout_is_undecidable() -> None:
    result = interpret_transcript(
        outcome(TargetCallResult.INCOMPLETE, timeout=TIMEOUT),
        SKILL_ID,
    )

    assert result == TranscriptResult(
        actual=None,
        error="OpenCode timed out before the target skill call completed",
        diagnostics=(TIMEOUT_DIAGNOSTIC,),
    )


def test_completed_target_call_triggers() -> None:
    result = interpret_transcript(outcome(TargetCallResult.COMPLETED), SKILL_ID)

    assert result == TranscriptResult(actual=True)


def test_clean_run_without_target_call_is_not_triggered() -> None:
    result = interpret_transcript(outcome(), SKILL_ID)

    assert result == TranscriptResult(actual=False)


# RunErrorPolicyTest


def test_run_error_without_completed_call_is_undecidable() -> None:
    result = interpret_transcript(
        outcome(run_errors=("probe failed",)),
        SKILL_ID,
    )

    assert result == TranscriptResult(
        actual=None,
        error="probe failed",
        diagnostics=("probe failed",),
    )


def test_run_error_after_completed_target_call_is_undecidable() -> None:
    result = interpret_transcript(
        outcome(
            TargetCallResult.COMPLETED,
            run_errors=("first", "second"),
        ),
        SKILL_ID,
    )

    assert result == TranscriptResult(
        actual=None,
        error="first; second",
        diagnostics=("first", "second"),
    )


def test_run_error_is_reported_before_target_error() -> None:
    result = interpret_transcript(
        outcome(
            TargetCallResult.ERROR,
            target_error="denied",
            run_errors=("probe failed",),
        ),
        SKILL_ID,
    )

    assert result == TranscriptResult(
        actual=None,
        error="probe failed",
        diagnostics=("probe failed",),
    )


# TimeoutPolicyTest


def test_timeout_after_completed_target_call_triggers_with_note() -> None:
    result = interpret_transcript(
        outcome(TargetCallResult.COMPLETED, timeout=TIMEOUT),
        SKILL_ID,
    )

    assert result == TranscriptResult(
        actual=True,
        note="OpenCode timed out after the target skill call",
        diagnostics=(TIMEOUT_DIAGNOSTIC,),
    )


def test_timeout_before_target_call_is_undecidable() -> None:
    result = interpret_transcript(outcome(timeout=TIMEOUT), SKILL_ID)

    assert result == TranscriptResult(
        actual=None,
        error="OpenCode timed out before loading my-skill",
        diagnostics=(TIMEOUT_DIAGNOSTIC,),
    )


def test_timeout_note_outranks_nonzero_exit_note() -> None:
    result = interpret_transcript(
        outcome(TargetCallResult.COMPLETED, timeout=TIMEOUT, returncode=143),
        SKILL_ID,
    )

    assert result == TranscriptResult(
        actual=True,
        note="OpenCode timed out after the target skill call",
        diagnostics=(TIMEOUT_DIAGNOSTIC,),
    )


def test_timeout_diagnostic_survives_a_run_error() -> None:
    result = interpret_transcript(
        outcome(
            TargetCallResult.COMPLETED,
            run_errors=("probe failed",),
            timeout=TIMEOUT,
        ),
        SKILL_ID,
    )

    assert result == TranscriptResult(
        actual=None,
        error="probe failed",
        diagnostics=("probe failed", TIMEOUT_DIAGNOSTIC),
    )


def test_timeout_diagnostic_survives_a_target_call_error() -> None:
    result = interpret_transcript(
        outcome(
            TargetCallResult.ERROR,
            target_error="denied",
            timeout=TIMEOUT,
        ),
        SKILL_ID,
    )

    assert result == TranscriptResult(
        actual=None,
        error="target skill call failed: denied",
        diagnostics=(TIMEOUT_DIAGNOSTIC,),
    )


def test_timeout_diagnostic_reports_limit_and_sigkill_termination() -> None:
    result = interpret_transcript(
        outcome(timeout=TimeoutObservation(limit=0.5, termination=Termination.SIGKILL)),
        SKILL_ID,
    )

    assert result == TranscriptResult(
        actual=None,
        error="OpenCode timed out before loading my-skill",
        diagnostics=("probe timed out after 0.5s; sent SIGTERM, then SIGKILL",),
    )


# ExitStatusPolicyTest


def test_nonzero_exit_without_target_call_is_undecidable() -> None:
    result = interpret_transcript(outcome(returncode=1), SKILL_ID)

    assert result == TranscriptResult(
        actual=None,
        error="OpenCode exited with 1 without loading my-skill",
    )


def test_nonzero_exit_after_completed_target_call_triggers_with_note() -> None:
    result = interpret_transcript(
        outcome(TargetCallResult.COMPLETED, returncode=2),
        SKILL_ID,
    )

    assert result == TranscriptResult(
        actual=True,
        note="OpenCode exited with 2 after the target skill call",
    )


# MalformedPolicyTest


def test_malformed_input_without_target_call_is_undecidable() -> None:
    result = interpret_transcript(outcome(malformed=True), SKILL_ID)

    assert result == TranscriptResult(
        actual=None,
        error="transcript contained a malformed line",
    )


def test_malformed_input_after_completed_target_call_still_triggers() -> None:
    result = interpret_transcript(
        outcome(TargetCallResult.COMPLETED, malformed=True),
        SKILL_ID,
    )

    assert result == TranscriptResult(actual=True)


# DiagnosticsPolicyTest


def test_other_skill_calls_are_diagnostics_without_deciding_the_verdict() -> None:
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

    assert result == TranscriptResult(
        actual=False,
        diagnostics=(
            "other skill loaded: loaded-skill",
            "other skill call failed: failed-skill",
            "other skill call: pending-skill (running)",
        ),
    )


def test_other_skill_calls_and_run_errors_keep_their_wording_and_order() -> None:
    result = interpret_transcript(
        outcome(
            other_skills=(
                OtherSkillCall("loaded-skill", "completed"),
                OtherSkillCall("failed-skill", "error"),
                OtherSkillCall("pending-skill", "running"),
            ),
            run_errors=("probe failed",),
        ),
        SKILL_ID,
    )

    assert result == TranscriptResult(
        actual=None,
        error="probe failed",
        diagnostics=(
            "other skill loaded: loaded-skill",
            "other skill call failed: failed-skill",
            "other skill call: pending-skill (running)",
            "probe failed",
        ),
    )
