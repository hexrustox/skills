"""Shared OpenCode adapter for role execution, version reading, and transcripts."""

from __future__ import annotations

import os
import re
import subprocess
from collections.abc import Iterable
from dataclasses import dataclass
from enum import IntEnum, StrEnum

__all__ = [
    "OpenCodeError",
    "OpenCodeRunOutcome",
    "OtherSkillCall",
    "PermissionProfile",
    "Role",
    "RoleRun",
    "TargetCallResult",
    "Termination",
    "TimeoutObservation",
    "format_timeout",
    "interpret_run",
    "prepare_role",
    "read_version",
    "run_role",
]

_TERMINATION_GRACE_SECONDS = 1.0


class OpenCodeError(Exception):
    """Raised when OpenCode cannot be launched or queried."""


_PATH_ACTIONS = frozenset({"read", "edit"})
_ACTION_WIDE_ACTIONS = frozenset({"glob", "grep"})
_RESOURCE_ID_ACTIONS = frozenset({"skill", "subagent"})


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

    A profile begins with a deny-all baseline. Callers declare read and edit
    directory scopes, exclusions, specifically allowed files, action-wide glob
    and grep access, and allowed skills and subagents.
    """

    def __init__(self, base: str | os.PathLike[str] | None = None) -> None:
        self._base = None if base is None else os.path.abspath(os.fspath(base))
        self._path_declarations: list[_PathDeclaration] = []
        self._action_grants: list[str] = []
        self._skills: list[str] = []
        self._subagents: list[str] = []
        self._own_subagent = False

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
        """Allow a skill identifier for this profile; repeated calls accumulate."""
        self._allow_resource_id(self._skills, skill, "skill")

    def allow_subagent(self, agent_id: str) -> None:
        """Allow a subagent ID for this profile; repeated calls accumulate."""
        self._allow_resource_id(self._subagents, agent_id, "subagent")

    def allow_own_subagent(self) -> None:
        """Allow the profile's own role ID as a subagent when the role is written."""
        self._own_subagent = True

    @staticmethod
    def _allow_resource_id(values: list[str], value: str, label: str) -> None:
        if not isinstance(value, str) or not value:
            raise ValueError(f"{label} identifier must be a non-empty string")
        if value not in values:
            values.append(value)

    def allows(self, action: str, path: str | os.PathLike[str]) -> bool:
        """Return effective access for an action on a path from the base."""
        target = os.fspath(path)
        if action in _RESOURCE_ID_ACTIONS:
            return self._evaluate(action, target, None)
        base = self._require_base()
        absolute = os.path.normpath(
            target if os.path.isabs(target) else os.path.join(base, target)
        )
        relative = _relative_inside(absolute, base)
        return self._evaluate(action, absolute, relative)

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

    def _render_rules(self, agent_name: str | None = None) -> list[dict[str, str]]:
        rules = [{"action": "*", "resource": "*", "effect": "deny"}]
        for action in self._action_grants:
            rules.append({"action": action, "resource": "*", "effect": "allow"})
        for declaration in sorted(
            self._path_declarations, key=self._declaration_sort_key
        ):
            rules.extend(self._render_declaration(declaration))
        for skill in self._skills:
            rules.append({"action": "skill", "resource": skill, "effect": "allow"})
        for subagent in self._subagents:
            rules.append(
                {"action": "subagent", "resource": subagent, "effect": "allow"}
            )
        if self._own_subagent and agent_name is not None:
            rules.append(
                {"action": "subagent", "resource": agent_name, "effect": "allow"}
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
            if action in _RESOURCE_ID_ACTIONS or resource.startswith("/"):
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
class TimeoutObservation:
    """The configured limit and termination detail of a timed-out run."""

    limit: float
    termination: Termination


def format_timeout(timeout: TimeoutObservation, label: str) -> str:
    """Format a timeout observation with a caller-supplied label."""
    limit = f"{float(timeout.limit):g}s"
    message = f"{label} timed out after {limit}"
    if timeout.termination is Termination.SIGKILL:
        return f"{message}; sent SIGTERM, then SIGKILL"
    return f"{message}; sent SIGTERM"


@dataclass(frozen=True)
class OtherSkillCall:
    """Another skill called in a transcript and its latest reported status."""

    skill: str
    status: str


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


from ._outcome import OpenCodeRunOutcome, TargetCallResult, interpret_run
from ._role import Role, RoleRun, prepare_role, run_role
