"""Internal role lifecycle kernel for the OpenCode adapter."""

from __future__ import annotations

import os
import uuid
from dataclasses import dataclass
from pathlib import Path

from . import PermissionProfile, Termination, run, write_agent_config


@dataclass(frozen=True)
class Role:
    """A prepared OpenCode role ready to run."""

    agent_name: str
    working_directory: Path


@dataclass(frozen=True)
class RoleRun:
    """The captured outcome of one role run."""

    returncode: int
    stdout: str
    stderr: str
    termination: Termination | None = None
    timeout_limit: float | None = None

    @property
    def timed_out(self) -> bool:
        """Whether the role run exceeded its timeout."""
        return self.termination is not None

    def timeout_message(self, label: str) -> str:
        """Format the uniform timeout message with termination detail."""
        if not self.timed_out or self.timeout_limit is None:
            raise ValueError("role run did not time out")
        limit = f"{float(self.timeout_limit):g}s"
        message = f"{label} timed out after {limit}"
        if self.termination is Termination.SIGKILL:
            return f"{message}; sent SIGTERM, then SIGKILL"
        return f"{message}; sent SIGTERM"


def prepare_role(
    prefix: str,
    description: str,
    working_directory: str | os.PathLike[str],
    profile: PermissionProfile,
) -> Role:
    """Write a role's agent configuration and return its prepared value."""
    if not isinstance(prefix, str) or not prefix:
        raise ValueError("role prefix must be a non-empty string")
    directory = Path(os.fspath(working_directory))
    agent_name = f"{prefix}-{uuid.uuid4().hex}"
    write_agent_config(directory, agent_name, description, profile)
    return Role(agent_name=agent_name, working_directory=directory)


def run_role(
    role: Role,
    prompt: str,
    model: str,
    timeout: float | None = None,
    *,
    standalone: bool = False,
) -> RoleRun:
    """Run a prepared role through OpenCode and capture its outcome."""
    result = run(
        role.working_directory,
        role.agent_name,
        model,
        prompt,
        timeout,
        standalone=standalone,
    )
    return RoleRun(
        returncode=result.returncode,
        stdout=result.stdout,
        stderr=result.stderr,
        termination=result.termination,
        timeout_limit=timeout,
    )
