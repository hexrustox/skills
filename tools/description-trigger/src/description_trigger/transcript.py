"""Decide description-trigger verdicts from OpenCode run outcomes."""

from __future__ import annotations

from dataclasses import dataclass

import opencode_adapter


@dataclass(frozen=True)
class TranscriptResult:
    """The decided trigger outcome, or None when the run is undecidable."""

    actual: bool | None
    note: str | None = None
    error: str | None = None
    diagnostics: tuple[str, ...] = ()


def interpret_transcript(
    outcome: opencode_adapter.OpenCodeRunOutcome,
    skill_id: str,
) -> TranscriptResult:
    """Decide whether the target skill was loaded by a completed call.

    Errors are decisive: a run-level error or a target-call error is ERROR even
    when another target call completed. Pending and running updates only count
    when no target call reaches a terminal status. A timeout after a completed
    target call still triggers; a timeout before one is an error.
    """
    diagnostics = (
        tuple(
            _other_skill_diagnostic(call.skill, call.status)
            for call in outcome.other_skills
        )
        + outcome.run_errors
    )
    if outcome.timeout is not None:
        diagnostics += (opencode_adapter.format_timeout(outcome.timeout, "probe"),)

    if outcome.run_errors:
        return TranscriptResult(
            actual=None,
            error="; ".join(outcome.run_errors),
            diagnostics=diagnostics,
        )
    if outcome.target_call is opencode_adapter.TargetCallResult.ERROR:
        target_error = outcome.target_error or "skill call did not complete"
        return TranscriptResult(
            actual=None,
            error=f"target skill call failed: {target_error}",
            diagnostics=diagnostics,
        )
    if outcome.target_call is opencode_adapter.TargetCallResult.COMPLETED:
        if outcome.timed_out:
            note = "OpenCode timed out after the target skill call"
        elif outcome.returncode != 0:
            note = (
                f"OpenCode exited with {outcome.returncode} after the target skill call"
            )
        else:
            note = None
        return TranscriptResult(
            actual=True,
            note=note,
            diagnostics=diagnostics,
        )

    if outcome.target_call is opencode_adapter.TargetCallResult.INCOMPLETE:
        error = (
            "OpenCode timed out before the target skill call completed"
            if outcome.timed_out
            else "target skill call did not reach a terminal status"
        )
        return TranscriptResult(
            actual=None,
            error=error,
            diagnostics=diagnostics,
        )
    if outcome.timed_out:
        return TranscriptResult(
            actual=None,
            error=f"OpenCode timed out before loading {skill_id}",
            diagnostics=diagnostics,
        )
    if outcome.returncode != 0:
        return TranscriptResult(
            actual=None,
            error=(
                f"OpenCode exited with {outcome.returncode} without loading {skill_id}"
            ),
            diagnostics=diagnostics,
        )
    if outcome.malformed:
        return TranscriptResult(
            actual=None,
            error="transcript contained a malformed line",
            diagnostics=diagnostics,
        )
    return TranscriptResult(actual=False, diagnostics=diagnostics)


def _other_skill_diagnostic(skill: str, status: str) -> str:
    if status == "completed":
        return f"other skill loaded: {skill}"
    if status == "error":
        return f"other skill call failed: {skill}"
    return f"other skill call: {skill} ({status})"
