"""Shared OpenCode adapter for runs, version probing, transcripts, and config."""

from __future__ import annotations

import json
import os
import signal
import subprocess
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

__all__ = [
    "OpenCodeError",
    "OtherSkillCall",
    "PermissionProfile",
    "ProcessRun",
    "Termination",
    "TranscriptFacts",
    "read_transcript",
    "read_version",
    "run",
    "write_agent_config",
]

_TERMINATION_GRACE_SECONDS = 1.0


class OpenCodeError(Exception):
    """Raised when OpenCode cannot be launched or probed."""


class PermissionProfile:
    """Ordered OpenCode permission rules beginning with a deny-all baseline."""

    def __init__(self) -> None:
        self._rules: list[dict[str, str]] = [
            {"action": "*", "resource": "*", "effect": "deny"}
        ]

    def allow(self, action: str, resource: str) -> None:
        """Append an allow rule for an action and resource."""
        self._append(action, resource, "allow")

    def deny(self, action: str, resource: str) -> None:
        """Append a deny rule for an action and resource."""
        self._append(action, resource, "deny")

    def allow_path(
        self,
        action: str,
        base: str | os.PathLike[str],
        path: str | os.PathLike[str],
    ) -> None:
        """Append relative-location then absolute-base allow rules for a path."""
        self._append_path(action, base, path, "allow")

    def deny_path(
        self,
        action: str,
        base: str | os.PathLike[str],
        path: str | os.PathLike[str],
    ) -> None:
        """Append relative-location then absolute-base deny rules for a path."""
        self._append_path(action, base, path, "deny")

    def rules(self) -> tuple[dict[str, str], ...]:
        """Return an immutable snapshot of the ordered permission rules."""
        return tuple(dict(rule) for rule in self._rules)

    def _append(self, action: str, resource: str, effect: str) -> None:
        self._rules.append({"action": action, "resource": resource, "effect": effect})

    def _append_path(
        self,
        action: str,
        base: str | os.PathLike[str],
        path: str | os.PathLike[str],
        effect: str,
    ) -> None:
        relative = os.fspath(path)
        self._append(action, relative, effect)
        self._append(action, os.path.join(os.fspath(base), relative), effect)


class Termination(StrEnum):
    """How a timed-out OpenCode run was stopped."""

    SIGTERM = "SIGTERM"
    SIGKILL = "SIGKILL"


@dataclass(frozen=True)
class ProcessRun:
    """The captured outcome of one OpenCode run."""

    returncode: int
    stdout: str
    stderr: str
    termination: Termination | None = None

    @property
    def timed_out(self) -> bool:
        """Whether the process exceeded its timeout."""
        return self.termination is not None


@dataclass(frozen=True)
class OtherSkillCall:
    """Another skill called in a transcript and its latest reported status."""

    skill: str
    status: str


@dataclass(frozen=True)
class TranscriptFacts:
    """Domain facts read from one OpenCode transcript."""

    target_completed: bool = False
    target_error: str | None = None
    target_incomplete: bool = False
    other_skills: tuple[OtherSkillCall, ...] = ()
    run_errors: tuple[str, ...] = ()
    malformed: bool = False
    final_output: str = ""


def run(
    cwd: str | os.PathLike[str],
    agent: str,
    model: str,
    prompt: str,
    timeout: float | None = None,
    *,
    standalone: bool = False,
) -> ProcessRun:
    """Run OpenCode once in ``cwd`` and capture its streams and exit status."""
    directory = os.fspath(cwd)
    command = [
        "opencode",
        "run",
        "--format",
        "json",
        "--agent",
        agent,
        "--model",
        model,
        "--archived",
    ]
    if standalone:
        command.append("--standalone")
    try:
        process = subprocess.Popen(
            command,
            cwd=directory,
            env={**os.environ, "PWD": directory},
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            start_new_session=True,
        )
    except OSError as error:
        raise OpenCodeError(
            f"could not run OpenCode in {directory}: {error}"
        ) from error

    termination: Termination | None = None
    try:
        stdout, stderr = process.communicate(input=prompt, timeout=timeout)
    except subprocess.TimeoutExpired:
        termination = Termination.SIGTERM
        _signal_process_group(process.pid, signal.SIGTERM)
        try:
            stdout, stderr = process.communicate(timeout=_TERMINATION_GRACE_SECONDS)
        except subprocess.TimeoutExpired:
            termination = Termination.SIGKILL
            _signal_process_group(process.pid, signal.SIGKILL)
            try:
                stdout, stderr = process.communicate(timeout=_TERMINATION_GRACE_SECONDS)
            except subprocess.TimeoutExpired:
                # A descendant that escaped the process group can hold the
                # capture pipes open after the direct process is gone.
                if process.stdout is not None:
                    process.stdout.close()
                if process.stderr is not None:
                    process.stderr.close()
                process.wait()
                stdout, stderr = "", ""

    return ProcessRun(
        returncode=process.returncode,
        stdout=stdout,
        stderr=stderr,
        termination=termination,
    )


def _signal_process_group(pid: int, signal_number: int) -> None:
    try:
        os.killpg(pid, signal_number)
    except ProcessLookupError:
        pass


def read_transcript(text: str, skill_id: str) -> TranscriptFacts:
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
    return TranscriptFacts(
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


def write_agent_config(
    directory: str | os.PathLike[str],
    agent_name: str,
    description: str,
    profile: PermissionProfile,
) -> None:
    """Write the run directory's OpenCode agent configuration."""
    config_path = Path(directory) / ".opencode" / "opencode.json"
    config = {
        "$schema": "https://opencode.ai/config.json",
        "agents": {
            agent_name: {
                "description": description,
                "mode": "primary",
                "permissions": list(profile.rules()),
            }
        },
    }
    try:
        config_path.parent.mkdir(parents=True, exist_ok=True)
        config_path.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    except OSError as error:
        raise OpenCodeError(
            f"could not write OpenCode agent config in {directory}: {error}"
        ) from error


def read_version() -> str:
    """Return the installed OpenCode version or reject the environment."""
    try:
        completed = subprocess.run(
            ["opencode", "--version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except OSError as error:
        raise OpenCodeError(f"could not run OpenCode: {error}") from error

    version = completed.stdout.strip() or completed.stderr.strip()
    if completed.returncode != 0:
        detail = f": {version}" if version else ""
        raise OpenCodeError(
            f"opencode --version exited with {completed.returncode}{detail}"
        )
    if not version:
        raise OpenCodeError("opencode --version printed nothing")
    return version
