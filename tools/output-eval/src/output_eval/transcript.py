"""Decide output-eval skill-load verdicts from OpenCode run outcomes."""

from __future__ import annotations

from dataclasses import dataclass

import opencode_adapter


@dataclass(frozen=True)
class LoadResult:
    """Whether the target skill loaded, or why that cannot be decided."""

    loaded: bool
    error: str | None = None
    note: str | None = None
    diagnostics: tuple[str, ...] = ()


def interpret_transcript(
    outcome: opencode_adapter.OpenCodeRunOutcome,
    skill_id: str,
) -> LoadResult:
    """Decide whether the target skill was loaded by a completed call.

    A completed target-skill call means loaded, but a timeout still fails the
    run. A missing, errored, or incomplete target-skill call is a load error.
    Run-level errors and malformed lines only decide the result when no target
    call completed; after a completed call they remain diagnostics.
    """
    diagnostics = (
        tuple(
            _other_skill_diagnostic(call.skill, call.status)
            for call in outcome.other_skills
        )
        + outcome.run_errors
    )

    if outcome.target_call is opencode_adapter.TargetCallResult.ERROR:
        target_error = outcome.target_error or "skill call did not complete"
        return LoadResult(
            loaded=False,
            error=f"target skill call failed: {target_error}",
            diagnostics=diagnostics,
        )
    if outcome.target_call is opencode_adapter.TargetCallResult.COMPLETED:
        if outcome.timed_out:
            return LoadResult(
                loaded=True,
                error="OpenCode timed out after the target skill call",
                diagnostics=diagnostics,
            )
        note = (
            f"OpenCode exited with {outcome.returncode} after the target skill call"
            if outcome.returncode != 0
            else None
        )
        return LoadResult(loaded=True, note=note, diagnostics=diagnostics)
    if outcome.target_call is opencode_adapter.TargetCallResult.INCOMPLETE:
        error = (
            "OpenCode timed out before the target skill call completed"
            if outcome.timed_out
            else "target skill call did not reach a terminal status"
        )
        return LoadResult(
            loaded=False,
            error=error,
            diagnostics=diagnostics,
        )
    if outcome.timed_out:
        return LoadResult(
            loaded=False,
            error=f"OpenCode timed out before loading {skill_id}",
            diagnostics=diagnostics,
        )
    if outcome.run_errors:
        return LoadResult(
            loaded=False,
            error="; ".join(outcome.run_errors),
            diagnostics=diagnostics,
        )
    if outcome.returncode != 0:
        return LoadResult(
            loaded=False,
            error=f"OpenCode exited with {outcome.returncode} without loading {skill_id}",
            diagnostics=diagnostics,
        )
    if outcome.malformed:
        return LoadResult(
            loaded=False,
            error="transcript contained a malformed line",
            diagnostics=diagnostics,
        )
    return LoadResult(
        loaded=False,
        error=f"target skill {skill_id} was not loaded",
        diagnostics=diagnostics,
    )


def _other_skill_diagnostic(skill: str, status: str) -> str:
    if status == "completed":
        return f"other skill loaded: {skill}"
    if status == "error":
        return f"other skill call failed: {skill}"
    return f"other skill call: {skill} ({status})"
