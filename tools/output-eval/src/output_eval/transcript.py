"""Decide output-eval skill-load verdicts from OpenCode transcript facts."""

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
    facts: opencode_adapter.TranscriptFacts,
    returncode: int,
    skill_id: str,
) -> LoadResult:
    """Decide whether the target skill was loaded by a completed call.

    A completed target-skill call means loaded. A missing, errored, or
    incomplete target-skill call is a load error. Run-level errors and
    malformed lines only decide the result when no target call completed; after
    a completed call they remain diagnostics.
    """
    diagnostics = (
        tuple(
            _other_skill_diagnostic(call.skill, call.status)
            for call in facts.other_skills
        )
        + facts.run_errors
    )

    if facts.target_error is not None:
        return LoadResult(
            loaded=False,
            error=f"target skill call failed: {facts.target_error}",
            diagnostics=diagnostics,
        )
    if facts.target_completed:
        note = (
            f"OpenCode exited with {returncode} after the target skill call"
            if returncode != 0
            else None
        )
        return LoadResult(loaded=True, note=note, diagnostics=diagnostics)
    if facts.target_incomplete:
        return LoadResult(
            loaded=False,
            error="target skill call did not reach a terminal status",
            diagnostics=diagnostics,
        )
    if facts.run_errors:
        return LoadResult(
            loaded=False,
            error="; ".join(facts.run_errors),
            diagnostics=diagnostics,
        )
    if returncode != 0:
        return LoadResult(
            loaded=False,
            error=f"OpenCode exited with {returncode} without loading {skill_id}",
            diagnostics=diagnostics,
        )
    if facts.malformed:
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
