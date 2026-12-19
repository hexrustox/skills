"""Internal role lifecycle kernel for the OpenCode adapter."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import uuid
from dataclasses import dataclass
from pathlib import Path

from . import OpenCodeError, PermissionProfile, Termination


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


@dataclass(frozen=True)
class ProcessRun:
    """The captured outcome of one raw OpenCode process run."""

    returncode: int
    stdout: str
    stderr: str
    termination: Termination | None = None

    @property
    def timed_out(self) -> bool:
        """Whether the process exceeded its timeout."""
        return self.termination is not None


def _termination_grace_seconds() -> float:
    from . import _TERMINATION_GRACE_SECONDS

    return _TERMINATION_GRACE_SECONDS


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
            stdout, stderr = process.communicate(timeout=_termination_grace_seconds())
        except subprocess.TimeoutExpired:
            termination = Termination.SIGKILL
            _signal_process_group(process.pid, signal.SIGKILL)
            try:
                stdout, stderr = process.communicate(
                    timeout=_termination_grace_seconds()
                )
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
                "permissions": profile._render_rules(),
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
