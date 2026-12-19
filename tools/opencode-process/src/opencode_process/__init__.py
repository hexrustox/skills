"""Launch OpenCode runs and probe the installed OpenCode version."""

from __future__ import annotations

import os
import signal
import subprocess
from dataclasses import dataclass
from enum import StrEnum

__all__ = [
    "OpenCodeError",
    "ProcessRun",
    "Termination",
    "read_version",
    "run",
]

_TERMINATION_GRACE_SECONDS = 1.0


class OpenCodeError(Exception):
    """Raised when an OpenCode process cannot be launched or probed."""


class Termination(StrEnum):
    """How a timed-out OpenCode process was stopped."""

    SIGTERM = "SIGTERM"
    SIGKILL = "SIGKILL"


@dataclass(frozen=True)
class ProcessRun:
    """The captured outcome of one OpenCode process."""

    returncode: int
    stdout: str
    stderr: str
    termination: Termination | None = None

    @property
    def timed_out(self) -> bool:
        """Whether the process exceeded its timeout."""
        return self.termination is not None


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
