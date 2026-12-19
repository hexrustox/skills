"""Shared OpenCode adapter for runs, version probing, transcripts, and config."""

from __future__ import annotations

import json
import os
import re
import signal
import subprocess
from collections.abc import Iterable
from dataclasses import dataclass
from enum import IntEnum, StrEnum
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


_PATH_ACTIONS = frozenset({"read", "edit"})
_ACTION_WIDE_ACTIONS = frozenset({"glob", "grep"})


class _DeclarationKind(IntEnum):
    DIRECTORY_GRANT = 0
    EXCLUSION = 1
    FILE_GRANT = 2


@dataclass(frozen=True)
class _PathDeclaration:
    action: str
    path: str
    effect: str
    kind: _DeclarationKind


def _require_path_action(action: str) -> None:
    if action not in _PATH_ACTIONS:
        raise ValueError(
            f"unsupported path action {action!r}; expected one of: edit, read"
        )


def _wildcard_match(pattern: str, value: str) -> bool:
    parts: list[str] = []
    for character in pattern:
        if character == "*":
            parts.append(".*")
        elif character == "?":
            parts.append(".")
        else:
            parts.append(re.escape(character))
    return re.fullmatch("".join(parts), value) is not None


def _relative_inside(path: str, base: str) -> str | None:
    if path == base:
        return None
    try:
        relative = os.path.relpath(path, base)
    except ValueError:
        return None
    if (
        relative == ".."
        or relative.startswith(f"..{os.sep}")
        or os.path.isabs(relative)
    ):
        return None
    return relative.replace(os.sep, "/")


class PermissionProfile:
    """Declarative permission intent composed into OpenCode permission rules.

    A profile begins with a deny-all baseline. Declarative callers declare
    read and edit directory scopes, exclusions, specifically allowed files,
    action-wide glob and grep access, and at most one allowed skill. The legacy
    raw-rule methods remain available while roles migrate to declarations.
    """

    def __init__(self, base: str | os.PathLike[str] | None = None) -> None:
        self._base = None if base is None else os.path.abspath(os.fspath(base))
        self._raw_rules: list[dict[str, str]] = []
        self._path_declarations: list[_PathDeclaration] = []
        self._action_grants: list[str] = []
        self._skill: str | None = None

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

    def allow_directory(
        self,
        action: str,
        path: str | os.PathLike[str],
        *,
        exclude: Iterable[str | os.PathLike[str]] = (),
    ) -> None:
        """Grant action to contained descendants of a directory scope.

        Relative exclusions are resolved from the granted directory scope.
        """
        _require_path_action(action)
        normalized = self._normalize_path(path)
        exclusions = [
            self._normalize_path(excluded, scope=normalized) for excluded in exclude
        ]
        self._path_declarations.append(
            _PathDeclaration(
                action, normalized, "allow", _DeclarationKind.DIRECTORY_GRANT
            )
        )
        for exclusion in exclusions:
            self._path_declarations.append(
                _PathDeclaration(action, exclusion, "deny", _DeclarationKind.EXCLUSION)
            )

    def exclude(
        self,
        action: str,
        path: str | os.PathLike[str],
    ) -> None:
        """Deny action on a path relative to the base and its descendants."""
        _require_path_action(action)
        normalized = self._normalize_path(path)
        self._path_declarations.append(
            _PathDeclaration(action, normalized, "deny", _DeclarationKind.EXCLUSION)
        )

    def allow_file(
        self,
        action: str,
        path: str | os.PathLike[str],
    ) -> None:
        """Grant action to exactly one file relative to the base."""
        _require_path_action(action)
        normalized = self._normalize_path(path)
        self._path_declarations.append(
            _PathDeclaration(action, normalized, "allow", _DeclarationKind.FILE_GRANT)
        )

    def allow_action(self, action: str) -> None:
        """Grant action-wide glob or grep access."""
        if action not in _ACTION_WIDE_ACTIONS:
            raise ValueError(
                f"unsupported action-wide permission {action!r}; "
                "expected one of: glob, grep"
            )
        if action not in self._action_grants:
            self._action_grants.append(action)

    def allow_skill(self, skill: str) -> None:
        """Allow one skill identifier for this profile."""
        if not isinstance(skill, str) or not skill:
            raise ValueError("skill identifier must be a non-empty string")
        if self._skill is not None:
            raise ValueError("a permission profile allows at most one skill")
        self._skill = skill

    def allows(self, action: str, path: str | os.PathLike[str]) -> bool:
        """Return effective access for an action on a path from the base."""
        base = self._require_base()
        target = os.fspath(path)
        if action == "skill":
            return self._evaluate(action, target, None)
        absolute = os.path.normpath(
            target if os.path.isabs(target) else os.path.join(base, target)
        )
        relative = _relative_inside(absolute, base)
        return self._evaluate(action, absolute, relative)

    def rules(self) -> tuple[dict[str, str], ...]:
        """Return an immutable snapshot of the ordered permission rules."""
        return tuple(dict(rule) for rule in self._render_rules())

    def _append(self, action: str, resource: str, effect: str) -> None:
        self._raw_rules.append(
            {"action": action, "resource": resource, "effect": effect}
        )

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

    def _require_base(self) -> str:
        if self._base is None:
            raise ValueError("permission profile requires a base directory")
        return self._base

    def _normalize_path(
        self,
        path: str | os.PathLike[str],
        *,
        scope: str | None = None,
    ) -> str:
        base = self._require_base()
        raw = os.fspath(path)
        if "*" in raw or "?" in raw:
            raise ValueError(
                f"permission path {raw!r} must be a filesystem path, not a pattern"
            )
        if os.path.isabs(raw):
            candidate = raw
        elif scope is not None:
            candidate = os.path.join(base, scope, raw)
        else:
            candidate = os.path.join(base, raw)
        absolute = os.path.normpath(candidate)
        relative = _relative_inside(absolute, base)
        if relative is None:
            if absolute == base:
                relative = "."
            else:
                raise ValueError(f"permission path {raw!r} is outside base directory")
        if (
            scope is not None
            and scope != "."
            and relative != scope
            and not relative.startswith(f"{scope}/")
        ):
            raise ValueError(
                f"permission path {raw!r} is outside directory scope {scope!r}"
            )
        return relative

    def _render_rules(self) -> list[dict[str, str]]:
        rules = [{"action": "*", "resource": "*", "effect": "deny"}]
        for action in self._action_grants:
            rules.append({"action": action, "resource": "*", "effect": "allow"})
        for declaration in sorted(
            self._path_declarations, key=self._declaration_sort_key
        ):
            rules.extend(self._render_declaration(declaration))
        rules.extend(dict(rule) for rule in self._raw_rules)
        if self._skill is not None:
            rules.append(
                {"action": "skill", "resource": self._skill, "effect": "allow"}
            )
        return rules

    @staticmethod
    def _declaration_sort_key(declaration: _PathDeclaration) -> tuple[int, int, str]:
        depth = 0 if declaration.path == "." else len(declaration.path.split("/"))
        return (depth, declaration.kind.value, declaration.path)

    def _render_declaration(
        self, declaration: _PathDeclaration
    ) -> list[dict[str, str]]:
        base = self._require_base()
        relative = declaration.path
        if declaration.kind is _DeclarationKind.FILE_GRANT:
            patterns = [relative]
        elif declaration.kind is _DeclarationKind.DIRECTORY_GRANT:
            patterns = ["*" if relative == "." else f"{relative}/*"]
        else:
            exact = "*" if relative == "." else relative
            descendant = "*" if relative == "." else f"{relative}/*"
            patterns = list(dict.fromkeys((exact, descendant)))
        rules: list[dict[str, str]] = []
        for pattern in patterns:
            absolute = os.path.join(base, pattern)
            rules.append(
                {
                    "action": declaration.action,
                    "resource": pattern,
                    "effect": declaration.effect,
                }
            )
            rules.append(
                {
                    "action": declaration.action,
                    "resource": absolute,
                    "effect": declaration.effect,
                }
            )
        return rules

    def _evaluate(
        self,
        action: str,
        target: str,
        relative: str | None,
    ) -> bool:
        effect = "deny"
        for rule in self._render_rules():
            rule_action = rule["action"]
            if rule_action != "*" and rule_action != action:
                continue
            resource = rule["resource"]
            if action == "skill" or resource.startswith("/"):
                matched = _wildcard_match(resource, target)
            elif action in _ACTION_WIDE_ACTIONS and resource == "*":
                matched = True
            else:
                matched = relative is not None and _wildcard_match(resource, relative)
            if matched:
                effect = rule["effect"]
        return effect == "allow"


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
