"""Interpret OpenCode JSON transcripts for skill loading and target output."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

CURRENT_SKILL_FIELD = "id"
LEGACY_SKILL_FIELD = "name"


@dataclass(frozen=True)
class LoadResult:
    """Whether the target skill loaded, or why that cannot be decided."""

    loaded: bool
    error: str | None = None
    note: str | None = None
    diagnostics: tuple[str, ...] = ()


def interpret_transcript(text: str, returncode: int, skill_id: str) -> LoadResult:
    """Decide whether the target skill was loaded by a completed call.

    A completed target-skill call means loaded. A missing, errored, or
    incomplete target-skill call is a load error. Run-level errors and
    malformed lines only decide the result when no target call completed; after
    a completed call they remain diagnostics.
    """
    events, malformed = _json_events(text)
    completed_target = False
    target_error: str | None = None
    incomplete_target = False
    run_errors: list[str] = []
    other_skills: dict[str, str] = {}

    for event in events:
        event_type = event.get("type")
        if not isinstance(event_type, str) or not event_type:
            malformed = True
            continue
        if event_type == "error":
            run_errors.append(_error_message(event))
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
            target_error = _tool_error_message(state)
        else:
            incomplete_target = True

    other_diagnostics = [
        _other_skill_diagnostic(skill, status) for skill, status in other_skills.items()
    ]
    diagnostics = tuple(other_diagnostics + run_errors)

    if target_error is not None:
        return LoadResult(
            loaded=False,
            error=f"target skill call failed: {target_error}",
            diagnostics=diagnostics,
        )
    if completed_target:
        note = (
            f"OpenCode exited with {returncode} after the target skill call"
            if returncode != 0
            else None
        )
        return LoadResult(loaded=True, note=note, diagnostics=diagnostics)
    if incomplete_target:
        return LoadResult(
            loaded=False,
            error="target skill call did not reach a terminal status",
            diagnostics=diagnostics,
        )
    if run_errors:
        return LoadResult(
            loaded=False,
            error="; ".join(run_errors),
            diagnostics=diagnostics,
        )
    if returncode != 0:
        return LoadResult(
            loaded=False,
            error=f"OpenCode exited with {returncode} without loading {skill_id}",
            diagnostics=diagnostics,
        )
    if malformed:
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


def extract_final_output(text: str) -> str:
    """Return the text of the last assistant message in a JSON transcript."""
    events, _ = _json_events(text)
    messages: dict[str, list[str]] = {}
    for event in events:
        if event.get("type") != "text":
            continue
        part = event.get("part")
        if not isinstance(part, dict) or part.get("type") != "text":
            continue
        message_id = part.get("messageID")
        if not isinstance(message_id, str) or not message_id:
            continue
        chunk = part.get("text")
        if not isinstance(chunk, str):
            continue
        messages.setdefault(message_id, []).append(chunk)
    if not messages:
        return ""
    return "".join(next(reversed(messages.values())))


def _json_events(text: str) -> tuple[list[dict[str, Any]], bool]:
    events: list[dict[str, Any]] = []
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
        events.append(event)
    return events, malformed


def _other_skill_diagnostic(skill: str, status: str) -> str:
    if status == "completed":
        return f"other skill loaded: {skill}"
    if status == "error":
        return f"other skill call failed: {skill}"
    return f"other skill call: {skill} ({status})"


def _skill_identifiers(value: Any) -> tuple[str, ...]:
    if not isinstance(value, dict):
        return ()
    return tuple(
        candidate
        for field in (CURRENT_SKILL_FIELD, LEGACY_SKILL_FIELD)
        if isinstance(candidate := value.get(field), str) and candidate
    )


def _message(value: Any, fallback: str) -> str:
    if isinstance(value, str) and value:
        return value
    if isinstance(value, dict):
        message = value.get("message")
        if isinstance(message, str) and message:
            return message
    return fallback


def _error_message(event: dict[str, Any]) -> str:
    return _message(event.get("error"), "OpenCode reported an error")


def _tool_error_message(state: dict[str, Any]) -> str:
    return _message(state.get("error"), "skill call did not complete")
