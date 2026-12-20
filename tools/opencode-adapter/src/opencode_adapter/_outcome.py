"""Interpret one captured OpenCode run as structured observations."""

from __future__ import annotations

import json
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Protocol

from . import OtherSkillCall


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


@dataclass(frozen=True)
class _TranscriptFacts:
    """Domain facts read from one OpenCode transcript."""

    target_completed: bool = False
    target_error: str | None = None
    target_incomplete: bool = False
    other_skills: tuple[OtherSkillCall, ...] = ()
    run_errors: tuple[str, ...] = ()
    malformed: bool = False
    final_output: str = ""


def interpret_run(run: _CapturedRun, skill_id: str) -> OpenCodeRunOutcome:
    """Interpret one captured OpenCode run and target skill into its outcome."""
    facts = _read_transcript(run.stdout, skill_id)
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


def _read_transcript(text: str, skill_id: str) -> _TranscriptFacts:
    """Read target-skill, error, malformed, and final-output facts once."""
    completed_target = False
    target_error: str | None = None
    incomplete_target = False
    other_skills: dict[str, str] = {}
    run_errors: list[str] = []
    messages: dict[str, list[str]] = {}
    malformed = False
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            malformed = True
            continue
        if not isinstance(event, dict):
            malformed = True
            continue
        if event.get("type") == "text":
            part = event.get("part")
            if isinstance(part, dict) and part.get("type") == "text":
                message_id = part.get("messageID")
                chunk = part.get("text")
                if (
                    isinstance(message_id, str)
                    and message_id
                    and isinstance(chunk, str)
                ):
                    messages.setdefault(message_id, []).append(chunk)
        event_type = event.get("type")
        if not isinstance(event_type, str) or not event_type:
            malformed = True
            continue
        if event_type == "error":
            run_errors.append(
                _message(event.get("error"), "OpenCode reported an error")
            )
            continue
        if event_type != "tool_use":
            continue
        part = event.get("part")
        if not isinstance(part, dict):
            malformed = True
            continue
        part_type = part.get("type")
        if not isinstance(part_type, str) or part_type != "tool":
            malformed = True
            continue
        tool = part.get("tool")
        if not isinstance(tool, str) or not tool:
            malformed = True
            continue
        if tool != "skill":
            continue
        state = part.get("state")
        if not isinstance(state, dict):
            malformed = True
            continue
        identifiers = _skill_identifiers(state.get("input"))
        if not identifiers:
            malformed = True
            continue
        status = state.get("status")
        status_text = status if isinstance(status, str) else "unknown"
        if skill_id not in identifiers:
            other_skills[identifiers[0]] = status_text
            continue
        if status == "completed":
            completed_target = True
        elif status == "error":
            target_error = _message(state.get("error"), "skill call did not complete")
        else:
            incomplete_target = True
    return _TranscriptFacts(
        target_completed=completed_target,
        target_error=target_error,
        target_incomplete=incomplete_target,
        other_skills=tuple(
            OtherSkillCall(skill, status) for skill, status in other_skills.items()
        ),
        run_errors=tuple(run_errors),
        malformed=malformed,
        final_output=("".join(next(reversed(messages.values()))) if messages else ""),
    )


def _message(value: Any, fallback: str) -> str:
    if isinstance(value, str) and value:
        return value
    if isinstance(value, dict):
        message = value.get("message")
        if isinstance(message, str) and message:
            return message
    return fallback


def _skill_identifiers(value: Any) -> tuple[str, ...]:
    if not isinstance(value, dict):
        return ()
    return tuple(
        candidate
        for field in ("id", "name")
        if isinstance(candidate := value.get(field), str) and candidate
    )


def _target_call_result(facts: _TranscriptFacts) -> TargetCallResult:
    if facts.target_error is not None:
        return TargetCallResult.ERROR
    if facts.target_completed:
        return TargetCallResult.COMPLETED
    if facts.target_incomplete:
        return TargetCallResult.INCOMPLETE
    return TargetCallResult.ABSENT
