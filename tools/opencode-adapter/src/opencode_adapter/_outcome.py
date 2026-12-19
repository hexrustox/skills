"""Interpret one captured OpenCode run as structured observations."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from . import OtherSkillCall, TranscriptFacts, read_transcript


class _CapturedRun(Protocol):
    @property
    def returncode(self) -> int: ...

    @property
    def stdout(self) -> str: ...

    @property
    def timed_out(self) -> bool: ...


class TargetCallResult(StrEnum):
    """The closed result of the target skill call observed in a run."""

    ERROR = "error"
    COMPLETED = "completed"
    INCOMPLETE = "incomplete"
    ABSENT = "absent"


@dataclass(frozen=True)
class OpenCodeRunOutcome:
    """What one captured OpenCode run and target skill were observed to do."""

    target_call: TargetCallResult
    target_error: str | None = None
    timed_out: bool = False
    returncode: int = 0
    other_skills: tuple[OtherSkillCall, ...] = ()
    run_errors: tuple[str, ...] = ()
    malformed: bool = False
    final_output: str = ""


def interpret_run(run: _CapturedRun, skill_id: str) -> OpenCodeRunOutcome:
    """Interpret one captured OpenCode run and target skill into its outcome."""
    facts = read_transcript(run.stdout, skill_id)
    return OpenCodeRunOutcome(
        target_call=_target_call_result(facts),
        target_error=facts.target_error,
        timed_out=run.timed_out,
        returncode=run.returncode,
        other_skills=facts.other_skills,
        run_errors=facts.run_errors,
        malformed=facts.malformed,
        final_output=facts.final_output,
    )


def _target_call_result(facts: TranscriptFacts) -> TargetCallResult:
    if facts.target_error is not None:
        return TargetCallResult.ERROR
    if facts.target_completed:
        return TargetCallResult.COMPLETED
    if facts.target_incomplete:
        return TargetCallResult.INCOMPLETE
    return TargetCallResult.ABSENT
