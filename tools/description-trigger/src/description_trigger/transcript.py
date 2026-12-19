"""Decide description-trigger verdicts from OpenCode transcript facts."""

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
    facts: opencode_adapter.TranscriptFacts,
    returncode: int,
    skill_id: str,
    *,
    timed_out: bool = False,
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
            for call in facts.other_skills
        )
        + facts.run_errors
    )

    if facts.run_errors:
        return TranscriptResult(
            actual=None,
            error="; ".join(facts.run_errors),
            diagnostics=diagnostics,
        )
    if facts.target_error is not None:
        return TranscriptResult(
            actual=None,
            error=f"target skill call failed: {facts.target_error}",
            diagnostics=diagnostics,
        )
    if facts.target_completed:
        if timed_out:
            note = "OpenCode timed out after the target skill call"
        elif returncode != 0:
            note = f"OpenCode exited with {returncode} after the target skill call"
        else:
            note = None
        return TranscriptResult(
            actual=True,
            note=note,
            diagnostics=diagnostics,
        )

    if facts.target_incomplete:
        error = (
            "OpenCode timed out before the target skill call completed"
            if timed_out
            else "target skill call did not reach a terminal status"
        )
        return TranscriptResult(
            actual=None,
            error=error,
            diagnostics=diagnostics,
        )
    if timed_out:
        return TranscriptResult(
            actual=None,
            error=f"OpenCode timed out before loading {skill_id}",
            diagnostics=diagnostics,
        )
    if returncode != 0:
        return TranscriptResult(
            actual=None,
            error=f"OpenCode exited with {returncode} without loading {skill_id}",
            diagnostics=diagnostics,
        )
    if facts.malformed:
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
